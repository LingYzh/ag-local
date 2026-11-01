from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_equipment_enchant as enchant
from v5_server.business import h07_equipment_enchant_rules as rules
from v5_server.business import h07_equipment_rules as equipment_rules


_SEED_A = "0123456789abcdef0123456789abcdef"
_SEED_B = "fedcba9876543210fedcba9876543210"


def _fixture():
    selected = None
    for prefab_id, gear_config in sorted(equipment_rules.PREFABS.items()):
        slot_config = rules.SLOT_CONFIG_BY_PREFAB.get(prefab_id)
        if slot_config is None or slot_config["slot_num"] < 2:
            continue
        open_level = slot_config["slot_open_level"].get(2)
        if type(open_level) is not int:
            continue
        thresholds = equipment_rules.EXP_THRESHOLDS[gear_config["star"]]
        for break_level, level_cap in enumerate(gear_config["max_level"]):
            if level_cap >= open_level and open_level <= len(thresholds):
                selected = (
                    prefab_id,
                    break_level,
                    thresholds[open_level - 1],
                )
                break
        if selected is not None:
            break
    if selected is None:
        raise AssertionError("test fixture requires a prefab with two openable enchant slots")
    prefab_id, break_level, exp = selected
    provider = {
        "is_init": 0,
        "equip_list": [{
            "equip_id": 7001,
            "prefab_id": prefab_id,
            "exp": exp,
            "hero_id": 0,
            "is_lock": True,
            "now_break_level": break_level,
            "enchant_slot_list": [
                {
                    "id": 1,
                    "effect_list": [{"id": 1, "level": 1}, {"id": 2, "level": 1}],
                    "preview_list": [
                        {"effect_list": [{"id": 5, "level": 1}]},
                        {"effect_list": [{"id": 6, "level": 1}]},
                        {"effect_list": [{"id": 7, "level": 1}]},
                    ],
                },
                {
                    "id": 2,
                    "effect_list": [{"id": 3, "level": 1}, {"id": 4, "level": 1}],
                    "preview_list": [{"effect_list": [{"id": 8, "level": 1}]}],
                },
            ],
            "race": 0,
            "race_preview": 0,
        }],
    }
    own = {
        "hero_info_list": [{
            "hero_base_info": {"id": 1001},
            "unlock": 1,
            "equip": [],
        }]
    }
    values = {
        13009: provider,
        14009: deepcopy(own),
        15009: {},
        17009: {},
    }
    balances = {2: 100000, 40601: 100, 40602: 100, 40603: 100,
                40604: 100, 40701: 100}
    sources = {
        item_id: rules.ITEM_SOURCES[item_id]
        for item_id in balances
    }
    return values, own, balances, sources


def _tx(command, request, seed=_SEED_A):
    transaction = enchant.make_transaction(command, request, 123)
    if transaction is None:
        raise AssertionError(f"request unexpectedly rejected: {command} {request}")
    transaction["rng_seed"] = seed
    enchant.validate_intent(transaction)
    return transaction


def _gear(values):
    provider = values.get(13009, values)
    return provider["equip_list"][0]


def _slot(row, slot_id):
    return next(slot for slot in row["enchant_slot_list"] if slot["id"] == slot_id)


class EquipmentEnchantContractTests(unittest.TestCase):
    def test_rpc_shapes_and_server_only_seed(self):
        self.assertEqual(set(enchant.RPC_SPECS), {13028, 13030, 13032, 13034, 13044, 13046, 13060})
        self.assertNotIn("equip_inherit", enchant.TRANSACTION_KINDS)
        request = {"equip_id": 7001, "enchant_slot_id": 1, "pool_id": 3, "lock_type": 0}
        transaction = enchant.make_transaction(13028, request, 123)
        self.assertEqual(set(transaction), {
            "kind", "target_id", "items", "timestamp", "request", "rng_seed",
        })
        self.assertEqual(len(transaction["rng_seed"]), 32)
        self.assertEqual(transaction["items"], [])
        self.assertIsNone(enchant.make_transaction(
            13028, {**request, "rng_seed": _SEED_A}, 123,
        ))
        invalid = deepcopy(transaction)
        invalid["rng_seed"] = "not-a-server-seed"
        with self.assertRaisesRegex(ValueError, "intent-invalid"):
            enchant.validate_intent(invalid)

        # Persisted or tampered JSON may put arrays where typed integers/strings belong.
        self.assertIsNone(enchant.make_transaction(
            13028, {**request, "pool_id": []}, 123,
        ))
        invalid_request = deepcopy(transaction)
        invalid_request["request"]["pool_id"] = []
        with self.assertRaisesRegex(ValueError, "request-invalid"):
            enchant.validate_intent(invalid_request)
        invalid_kind = deepcopy(transaction)
        invalid_kind["kind"] = []
        with self.assertRaisesRegex(ValueError, "intent-invalid"):
            enchant.validate_intent(invalid_kind)

    def test_weighted_roll_is_replayable_and_preserves_locked_first_effect(self):
        values, own, _balances, _sources = _fixture()
        request = {"equip_id": 7001, "enchant_slot_id": 1, "pool_id": 3, "lock_type": 1}
        transaction = _tx(13028, request)
        first, _own, costs, _refunds = enchant.Projector(values).preview(
            transaction, own, values,
        )
        second, _own2, _costs2, _refunds2 = enchant.Projector(values).preview(
            transaction, own, values,
        )
        candidate = first._response["enchant_preview"]["effect_list"]
        self.assertEqual(candidate, second._response["enchant_preview"]["effect_list"])
        self.assertEqual(candidate[0], {"id": 1, "level": 1})
        self.assertEqual(costs, {2: 2500, 40603: 5})
        self.assertEqual(len(_slot(first._provider["equip_list"][0], 1)["preview_list"]), 4)

        # lock_type 2 is a documented symmetric local extension, not an observed wire value.
        second_lock = _tx(13028, {
            "equip_id": 7001, "enchant_slot_id": 1, "pool_id": 3, "lock_type": 2,
        }, _SEED_B)
        locked_second, _own3, _costs3, _refunds3 = enchant.Projector(values).preview(
            second_lock, own, values,
        )
        self.assertEqual(
            locked_second._response["enchant_preview"]["effect_list"][1],
            {"id": 2, "level": 1},
        )
        self.assertEqual(_costs3, {2: 2500, 40603: 5})

    def test_locked_roll_uses_lock_cost_instead_of_pool_cost(self):
        values, own, _balances, _sources = _fixture()
        normal, _own, normal_cost, _refunds = enchant.Projector(values).preview(
            _tx(13028, {
                "equip_id": 7001, "enchant_slot_id": 1, "pool_id": 3, "lock_type": 0,
            }),
            own,
            values,
        )
        locked, _own2, locked_cost, _refunds2 = enchant.Projector(values).preview(
            _tx(13028, {
                "equip_id": 7001, "enchant_slot_id": 1, "pool_id": 3, "lock_type": 1,
            }),
            own,
            values,
        )
        self.assertEqual(normal_cost, {2: 500, 40603: 1})
        self.assertEqual(locked_cost, {2: 2500, 40603: 5})

        with self.assertRaisesRegex(ValueError, "locked-pool-invalid"):
            enchant.Projector(values).preview(
                _tx(13028, {
                    "equip_id": 7001, "enchant_slot_id": 1, "pool_id": 1, "lock_type": 1,
                }),
                own,
                values,
            )

    def test_confirm_false_drops_only_selected_preview_and_confirm_true_applies_it(self):
        values, own, _balances, _sources = _fixture()
        rolled, _own, _costs, _refunds = enchant.Projector(values).preview(
            _tx(13028, {
                "equip_id": 7001, "enchant_slot_id": 1, "pool_id": 1, "lock_type": 0,
            }),
            own,
            values,
        )
        prior_response = deepcopy(rolled._response)
        original_effects = deepcopy(_slot(rolled._provider["equip_list"][0], 1)["effect_list"])
        discarded, _own, costs, _refunds = rolled.preview(
            _tx(13030, {
                "equip_id": 7001, "enchant_slot_id": 1, "confirm": False, "preview_index": 2,
            }),
            own,
            values,
        )
        slot_after_discard = _slot(discarded._provider["equip_list"][0], 1)
        self.assertEqual(len(slot_after_discard["preview_list"]), 3)
        self.assertEqual(slot_after_discard["effect_list"], original_effects)
        self.assertEqual(costs, {})
        self.assertEqual(discarded._response, {"result": 0})
        self.assertEqual(rolled._response, prior_response)

        invalid_intent = _tx(13030, {
            "equip_id": 7001, "enchant_slot_id": 1, "confirm": False, "preview_index": 2,
        })
        invalid_intent["rng_seed"] = "not-a-seed"
        with self.assertRaisesRegex(ValueError, "intent-invalid"):
            rolled.preview(invalid_intent, own, values)
        self.assertEqual(rolled._response, prior_response)

        confirmed, _own, _costs, _refunds = discarded.preview(
            _tx(13030, {
                "equip_id": 7001, "enchant_slot_id": 1, "confirm": True, "preview_index": 2,
            }),
            own,
            values,
        )
        confirmed_slot = _slot(confirmed._provider["equip_list"][0], 1)
        self.assertEqual(
            confirmed_slot["effect_list"],
            [{"id": 7, "level": 1}],
        )
        self.assertEqual(len(confirmed_slot["preview_list"]), 2)
        self.assertEqual(confirmed._response, {"result": 0})

    def test_discard_all_is_slot_local_and_preview_limit_is_five(self):
        values, own, _balances, _sources = _fixture()
        transaction = _tx(13044, {"equip_id": 7001, "enchant_slot_id": 1})
        cleared, _own, costs, _refunds = enchant.Projector(values).preview(
            transaction, own, values,
        )
        self.assertEqual(_slot(cleared._provider["equip_list"][0], 1)["preview_list"], [])
        self.assertEqual(len(_slot(cleared._provider["equip_list"][0], 2)["preview_list"]), 1)
        self.assertEqual(costs, {})

        full_values = deepcopy(values)
        _slot(_gear(full_values), 1)["preview_list"] = [
            {"effect_list": [{"id": skill_id, "level": 1}]}
            for skill_id in (5, 6, 7, 8, 9)
        ]
        before = deepcopy(full_values)
        with self.assertRaisesRegex(ValueError, "preview-limit"):
            enchant.Projector(full_values).preview(
                _tx(13028, {
                    "equip_id": 7001, "enchant_slot_id": 1, "pool_id": 1, "lock_type": 0,
                }),
                own,
                full_values,
            )
        self.assertEqual(full_values, before)

    def test_race_preview_confirm_and_cancel_follow_two_step_state(self):
        values, own, _balances, _sources = _fixture()
        transaction = _tx(13032, {"equip_id": 7001})
        projected, _own, costs, _refunds = enchant.Projector(values).preview(
            transaction, own, values,
        )
        preview = projected._response["race_preview"]
        self.assertIn(preview, rules.RACE_IDS)
        self.assertEqual(costs, {2: 1000, 40701: 1})
        self.assertEqual(_gear(projected._provider)["race"], 0)
        self.assertEqual(_gear(projected._provider)["race_preview"], preview)

        cancelled, _own, cancel_cost, _refunds = projected.preview(
            _tx(13034, {"equip_id": 7001, "confirm": False}),
            own,
            values,
        )
        self.assertEqual(cancel_cost, {})
        self.assertEqual(_gear(cancelled._provider)["race"], 0)
        self.assertEqual(_gear(cancelled._provider)["race_preview"], 0)

        committed, _own, _commit_cost, _refunds = projected.preview(
            _tx(13034, {"equip_id": 7001, "confirm": True}),
            own,
            values,
        )
        self.assertEqual(_gear(committed._provider)["race"], preview)
        self.assertEqual(_gear(committed._provider)["race_preview"], 0)

    def test_race_reset_ui_gate_rejects_unassigned_low_star_prefabs(self):
        values, own, _balances, _sources = _fixture()
        low_star_prefab = next(
            prefab_id for prefab_id, config in equipment_rules.PREFABS.items()
            if config["star"] == 4
        )
        low_star_values = deepcopy(values)
        low_star_gear = _gear(low_star_values)
        low_star_gear["prefab_id"] = low_star_prefab
        low_star_gear["race"] = 0
        before = deepcopy(low_star_values)
        with self.assertRaisesRegex(ValueError, "race-reset-unavailable"):
            enchant.Projector(low_star_values).preview(
                _tx(13032, {"equip_id": 7001}), own, low_star_values,
            )
        self.assertEqual(low_star_values, before)

        # Hero rebuild has its own owned-hero gate and can seed a valid hero-id race.
        hero_selected, _own, hero_cost, _refunds = enchant.Projector(
            low_star_values,
        ).preview(
            _tx(13046, {"equip_id": 7001, "hero_id": 1001}),
            own,
            low_star_values,
        )
        self.assertEqual(_gear(hero_selected._provider)["race"], 1001)
        self.assertEqual(hero_cost, {2: 10000, 40701: 20})

        low_star_gear["race"] = 1001
        hero_tagged_reset, _own, hero_tagged_cost, _refunds = enchant.Projector(
            low_star_values,
        ).preview(
            _tx(13032, {"equip_id": 7001}), own, low_star_values,
        )
        self.assertEqual(hero_tagged_cost, {2: 1000, 40701: 1})
        self.assertIn(_gear(hero_tagged_reset._provider)["race_preview"], rules.RACE_IDS)

        low_star_gear["race"] = rules.RACE_IDS[0]
        eligible, _own, costs, _refunds = enchant.Projector(low_star_values).preview(
            _tx(13032, {"equip_id": 7001}), own, low_star_values,
        )
        self.assertEqual(costs, {2: 1000, 40701: 1})
        self.assertIn(_gear(eligible._provider)["race_preview"], rules.RACE_IDS)

    def test_hero_race_stores_selected_hero_id_and_allows_same_faction(self):
        values, own, _balances, _sources = _fixture()
        hero_id = 1284
        self.assertEqual(rules.HERO_RACES[hero_id], 4)
        own["hero_info_list"].append({
            "hero_base_info": {"id": hero_id},
            "unlock": 1,
            "equip": [],
        })
        transaction = _tx(13046, {"equip_id": 7001, "hero_id": hero_id})

        # Ordinary race 4 is the same faction as HeroCfg[1284].race. The static
        # selector permits this target and native state stores 1284, not 4.
        same_faction_values = deepcopy(values)
        _gear(same_faction_values)["race"] = rules.HERO_RACES[hero_id]
        projected, _own, costs, _refunds = enchant.Projector(same_faction_values).preview(
            transaction, own, same_faction_values,
        )
        self.assertEqual(_gear(projected._provider)["race"], hero_id)
        self.assertEqual(_gear(projected._provider)["race_preview"], 0)
        self.assertEqual(costs, {2: 10000, 40701: 20})

        same_hero_values = deepcopy(values)
        _gear(same_hero_values)["race"] = hero_id
        with self.assertRaisesRegex(ValueError, "hero-race-unchanged"):
            enchant.Projector(same_hero_values).preview(
                transaction, own, same_hero_values,
            )

        unowned = deepcopy(own)
        next(
            hero for hero in unowned["hero_info_list"]
            if hero["hero_base_info"]["id"] == hero_id
        )["unlock"] = 0
        with self.assertRaisesRegex(ValueError, "hero-not-owned"):
            enchant.Projector(same_faction_values).preview(
                transaction, unowned, same_faction_values,
            )

    def test_hero_race_reopen_then_ordinary_race_reset(self):
        values, own, _balances, _sources = _fixture()
        hero_id = 1284
        own["hero_info_list"].append({
            "hero_base_info": {"id": hero_id},
            "unlock": 1,
            "equip": [],
        })
        hero_projected, _own, _costs, _refunds = enchant.Projector(values).preview(
            _tx(13046, {"equip_id": 7001, "hero_id": hero_id}), own, values,
        )
        persisted_values = deepcopy(values)
        hero_projected.render_into(persisted_values)
        self.assertEqual(_gear(persisted_values)["race"], hero_id)

        reopened, _own, costs, _refunds = enchant.Projector(persisted_values).preview(
            _tx(13032, {"equip_id": 7001}), own, persisted_values,
        )
        self.assertIn(_gear(reopened._provider)["race_preview"], rules.RACE_IDS)
        self.assertEqual(costs, {2: 1000, 40701: 1})

    def test_preview_copy_modes_isolate_public_results_and_share_readonly_context(self):
        values, own, _balances, _sources = _fixture()
        second = deepcopy(_gear(values))
        second["equip_id"] = 7002
        values[13009]["equip_list"].append(second)
        transaction = _tx(13032, {"equip_id": 7001})

        base = enchant.Projector(values)
        base_provider = deepcopy(base._provider)
        own_before = deepcopy(own)
        detached, detached_own, _costs, _refunds = base.preview(
            transaction, own, values,
        )
        detached._provider["equip_list"][0]["race"] = 77
        detached_own["hero_info_list"].clear()
        self.assertEqual(base._provider, base_provider)
        self.assertEqual(own, own_before)
        self.assertIsNot(detached._provider, base._provider)
        self.assertIsNot(detached_own, own)

        public_failure_base = enchant.Projector(values)
        public_failure_provider = deepcopy(public_failure_base._provider)
        prior_response = {"result": 0, "sentinel": True}
        public_failure_base._response = deepcopy(prior_response)
        with self.assertRaisesRegex(ValueError, "hero-not-owned"):
            public_failure_base.preview(
                _tx(13046, {"equip_id": 7001, "hero_id": 999999}), own, values,
            )
        self.assertEqual(public_failure_base._provider, public_failure_provider)
        self.assertEqual(public_failure_base._response, prior_response)

        shared_base = enchant.Projector(values)
        shared, shared_own, _costs, _refunds = shared_base.preview(
            transaction, own, values, shared=True,
        )
        self.assertIs(shared_own, own)
        self.assertIsNot(shared._provider, shared_base._provider)
        self.assertIsNot(
            shared._provider["equip_list"],
            shared_base._provider["equip_list"],
        )
        self.assertIsNot(
            shared._provider["equip_list"][0],
            shared_base._provider["equip_list"][0],
        )
        self.assertIs(
            shared._provider["equip_list"][1],
            shared_base._provider["equip_list"][1],
        )
        self.assertEqual(own, own_before)

        prior_response = {"result": 0, "sentinel": True}
        shared_base._response = deepcopy(prior_response)
        with self.assertRaisesRegex(ValueError, "hero-not-owned"):
            shared_base.preview(
                _tx(13046, {"equip_id": 7001, "hero_id": 999999}),
                own,
                values,
                shared=True,
            )
        self.assertEqual(shared_base._provider, base_provider)
        self.assertEqual(shared_base._response, prior_response)

    def test_directional_upgrade_replacement_lock_and_cost(self):
        values, own, _balances, _sources = _fixture()
        gear = _gear(values)
        slot = _slot(gear, 1)
        slot["preview_list"] = [{"effect_list": [{"id": 11, "level": 1}]}]
        transaction = _tx(13060, {
            "equip_id": 7001, "enchant_slot_id": 1, "seq": 1, "id": 1,
        })
        upgraded, _own, costs, _refunds = enchant.Projector(values).preview(
            transaction, own, values,
        )
        self.assertEqual(
            _slot(_gear(upgraded._provider), 1)["effect_list"][0],
            {"id": 1, "level": 2},
        )
        self.assertEqual(
            _slot(_gear(upgraded._provider), 1)["effect_list"][1],
            {"id": 2, "level": 1},
        )
        self.assertEqual(
            _slot(_gear(upgraded._provider), 1)["preview_list"],
            slot["preview_list"],
        )
        self.assertEqual(costs, {40604: 1})

        # Cross-sequence duplicates are accepted; replacing a different skill starts at level 1.
        replaced, _own, _costs, _refunds = enchant.Projector(values).preview(
            _tx(13060, {
                "equip_id": 7001, "enchant_slot_id": 1, "seq": 2, "id": 1,
            }, _SEED_B),
            own,
            values,
        )
        self.assertEqual(
            _slot(_gear(replaced._provider), 1)["effect_list"],
            [{"id": 1, "level": 1}, {"id": 1, "level": 1}],
        )

    def test_directional_max_rejects_without_mutating_any_state(self):
        values, own, balances, sources = _fixture()
        skill_id = next(skill_id for skill_id, level in rules.SKILL_LVMAX.items() if level == 4)
        _slot(_gear(values), 1)["effect_list"][0] = {
            "id": skill_id,
            "level": rules.SKILL_LVMAX[skill_id],
        }
        before_values, before_own, before_balances, before_sources = (
            deepcopy(values), deepcopy(own), deepcopy(balances), deepcopy(sources),
        )
        transaction = _tx(13060, {
            "equip_id": 7001, "enchant_slot_id": 1, "seq": 1, "id": skill_id,
        })
        with self.assertRaisesRegex(ValueError, "directional-skill-maxed"):
            enchant.Projector(values).apply(
                transaction, own, values, balances, sources,
            )
        self.assertEqual(values, before_values)
        self.assertEqual(own, before_own)
        self.assertEqual(balances, before_balances)
        self.assertEqual(sources, before_sources)

    def test_cost_source_conflict_and_insufficient_balance_are_atomic(self):
        values, own, balances, sources = _fixture()
        transaction = _tx(13028, {
            "equip_id": 7001, "enchant_slot_id": 1, "pool_id": 3, "lock_type": 0,
        })
        before_values, before_own, before_balances, before_sources = (
            deepcopy(values), deepcopy(own), deepcopy(balances), deepcopy(sources),
        )
        conflict = dict(sources)
        conflict[40603] = 15009
        with self.assertRaisesRegex(ValueError, "inventory-source-conflict"):
            enchant.Projector(values).apply(
                transaction, own, values, balances, conflict,
            )
        self.assertEqual(values, before_values)
        self.assertEqual(own, before_own)
        self.assertEqual(balances, before_balances)
        self.assertEqual(conflict[40603], 15009)

        low = dict(balances)
        low[2] = 499
        low_before = dict(low)
        with self.assertRaisesRegex(ValueError, "inventory-insufficient"):
            enchant.Projector(values).apply(
                transaction, own, values, low, sources,
            )
        self.assertEqual(values, before_values)
        self.assertEqual(own, before_own)
        self.assertEqual(low, low_before)
        self.assertEqual(sources, before_sources)


if __name__ == "__main__":
    unittest.main()
