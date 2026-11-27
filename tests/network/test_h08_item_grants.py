from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_item_grant_rules as rules
from v5_server.business import h08_item_grants as grants

_NOW = 1_793_000_000
_UINT32_MAX = 0xFFFFFFFF


def _own() -> dict:
    return {
        "hero_info_list": [],
        "piece_list": [{"id": 1066, "num": 2}],
        "proposal_list": [],
        "archives": [],
        "favorites": [],
    }


def _values() -> dict:
    return {
        10503: {"timestamp": _NOW},
        12009: {"hero_num": 57},
        13009: {"equip_list": []},
        15009: {"currency_list": [{"id": 1, "num": 7, "time_valid": 0}]},
        17009: {"material_list": [
            {"id": 20001, "num": 2},
            {"id": 30024, "num": 2},
            {"id": 41201, "num": 2},
            {"id": 1013011, "num": 2},
            {"id": 91020, "num": 2},
        ]},
        32009: {
            "icon_list": [], "icon_frame_list": [], "all_sticker_list": [],
            "all_background_list": [], "poster_background_list": [],
            "tag_info_list": [], "information_background_list": [],
            "all_foreground_list": [], "chat_bubble_list": [],
        },
        46011: {"servant_list": []},
        58001: {"furnitures": [
            {"furniture_id": 952201, "num": 4, "give_num": 2},
        ]},
    }


def _reward(item_id: int, num: int = 1) -> dict:
    return {"id": item_id, "num": num}


class ItemGrantTests(unittest.TestCase):
    def test_frozen_catalog_covers_shop_and_fixed_package_outputs(self):
        self.assertEqual(len(rules.SHOP2_CANDIDATE_IDS), 952)
        self.assertTrue(rules.SHOP2_CANDIDATE_IDS.issubset(rules.ITEM_RULES))
        self.assertTrue(rules.PACKAGE_CANDIDATE_IDS.issubset(rules.ITEM_RULES))
        self.assertTrue(rules.PACKAGE_OUTPUT_IDS.issubset(rules.ITEM_RULES))
        self.assertEqual(rules.ITEM_RULES[104701]["hero_id"], 1047)
        self.assertEqual(rules.ITEM_RULES[104701]["portrait_id"], 2110472)
        self.assertEqual(grants.wallet_provider(1), 15009)
        self.assertEqual(grants.wallet_provider(41201), 17009)
        self.assertEqual(grants.wallet_provider(91020), 17009)
        self.assertEqual(rules.ITEM_RULES[30013], {
            'id': 30013, 'limit': 0, 'param': {'1': 80}, 'source_table': 'ItemCfg',
            'sub_type': 2, 'time_configured': False, 'type': 10, 'use': 0})
        self.assertEqual(grants.wallet_provider(30013), 17009)
        self.assertEqual(grants.wallet_provider(952201), 58001)
        self.assertEqual(grants.wallet_provider(104701), None)

    def test_shop_11_and_shop_15_product_matrices_are_fully_routable(self):
        evidence = json.loads(
            (ROOT / "qa/h08-sample-completion-20261026/asset-evidence/evidence.json")
            .read_text(encoding="utf-8")
        )
        matrices = evidence["shop_product_matrices"]
        shop11 = matrices["static_shops"]["11"]
        shop15 = matrices["20007_provider_products"]["15"]
        self.assertEqual(len(shop11), 94)
        self.assertEqual(len(shop15), 108)
        self.assertTrue(all(int(row["give_id"]) in rules.ITEM_RULES for row in shop11))
        self.assertTrue(all(int(row["give_id"]) in rules.ITEM_RULES for row in shop15))

    def test_limit_one_skin_and_scene_rows_without_configured_time_are_permanent(self):
        rewards = [_reward(item_id) for item_id in (104903, 109503, 6049, 6057)]
        for item_id in (104903, 109503, 6049, 6057):
            with self.subTest(item_id=item_id):
                rule = rules.ITEM_RULES[item_id]
                self.assertEqual(rule["limit"], 1)
                self.assertFalse(rule["time_configured"])
                self.assertTrue(rule["permanent"])

        result = grants.grant_rewards(_own(), _values(), rewards, _NOW)
        self.assertEqual(
            grants.permanent_selections(rewards),
            ({1049: {104903}, 1095: {109503}}, {6049, 6057}),
        )
        self.assertEqual(
            [row for row in result.notifications[0][2]["normal_items"]],
            [
                {"id": 104903, "num": 1, "time_valid": 0},
                {"id": 109503, "num": 1, "time_valid": 0},
                {"id": 6049, "num": 1, "time_valid": 0},
                {"id": 6057, "num": 1, "time_valid": 0},
            ],
        )
        self.assertEqual(
            {row["hero_base_info"]["id"] for row in result.own["hero_info_list"]},
            {1049, 1095},
        )
        self.assertEqual(
            {row["skin_id"]: row["time"] for hero in result.own["hero_info_list"]
             for row in hero["unlocked_skin"]},
            {104903: 0, 109503: 0},
        )
        profile = result.provider_updates[32009]
        self.assertEqual(
            {row["id"] for row in profile["icon_list"]},
            {2110494, 2110954},
        )
        self.assertEqual(
            {row["id"] for row in profile["poster_background_list"]},
            {6049, 6057},
        )

    def test_routes_all_supported_item_types_atomically(self):
        item_ids = [
            1, 11066, 20001, 30024, 41201, 410001, 104701, 2540006,
            2110111, 2001, 3002, 1013011, 952201, 4001, 91020, 6000,
            7001, 8001, 11001, 9001, 30015,
        ]
        expected_types = set(rules.SUPPORTED_TYPES)
        self.assertEqual({rules.ITEM_RULES[item_id]["type"] for item_id in item_ids},
                         expected_types)
        rewards = [_reward(item_id) for item_id in item_ids]
        own, values = _own(), _values()
        before_own, before_values, before_rewards = deepcopy(own), deepcopy(values), deepcopy(rewards)

        result = grants.grant_rewards(
            own, values, rewards, _NOW, servant_uids=(70001,), equipment_uids=(81001,),
        )

        self.assertEqual(own, before_own)
        self.assertEqual(values, before_values)
        self.assertEqual(rewards, before_rewards)
        self.assertEqual(result.own["piece_list"], [{"id": 1066, "num": 3}])
        self.assertEqual(result.wallet_rewards, {
            1: 1, 20001: 1, 30024: 1, 41201: 1, 1013011: 1, 91020: 1, 952201: 1, 30015: 1,
        })
        self.assertEqual(result.wallet_sources[1], 15009)
        self.assertEqual(result.wallet_sources[41201], 17009)
        self.assertEqual(result.wallet_sources[30015], 17009)
        self.assertEqual(result.wallet_sources[952201], 58001)
        self.assertEqual(result.provider_updates[58001]["furnitures"], [
            {"furniture_id": 952201, "num": 5, "give_num": 2},
        ])
        self.assertEqual(result.provider_updates[13009]["equip_list"][0]["equip_id"], 81001)
        self.assertEqual(result.provider_updates[46011]["servant_list"], [
            {"uid": 70001, "id": 2540006, "stage": 1, "is_locked": 0},
        ])

        hero = next(row for row in result.own["hero_info_list"]
                    if row["hero_base_info"]["id"] == 1047)
        self.assertEqual(hero["unlock"], 0)
        self.assertEqual(hero["unlocked_skin"], [{"skin_id": 104701, "time": 0}])
        self.assertEqual(result.provider_updates[32009]["icon_list"], [
            {"id": 2110472, "lasted_time": 0, "obtain_time": _NOW},
            {"id": 2110111, "lasted_time": 0, "obtain_time": _NOW},
        ])
        self.assertEqual(values[12009]["hero_num"], 57)

        self.assertEqual(len(result.notifications), 1)
        command, message, payload = result.notifications[0]
        self.assertEqual((command, message), (17023, "p17_pb.sc_17023"))
        self.assertEqual(payload["equip_list"], [{
            "equip_id": 81001, "prefab_id": 410001, "num": 1,
            "enchant_slot_list": [], "race": rules.ITEM_RULES[410001]["race"],
        }])
        self.assertEqual(payload["weapon_list"], [
            {"uid": 70001, "item": {"id": 2540006, "num": 1}},
        ])
        normal = {row["id"]: row for row in payload["normal_items"]}
        self.assertEqual(normal[11066]["num"], 3)
        self.assertEqual(normal[104701], {"id": 104701, "num": 1, "time_valid": 0})
        for asset_id in (2110111, 2001, 3002, 4001, 6000, 7001, 8001, 11001, 9001):
            self.assertIn(asset_id, normal)

    def test_multiple_furniture_balances_share_one_provider_update(self):
        values = _values()
        rewards = [_reward(952201, 3), _reward(952202, 2)]
        result = grants.grant_rewards(_own(), values, rewards, _NOW)
        self.assertEqual(result.wallet_rewards, {952201: 3, 952202: 2})
        self.assertEqual(result.wallet_sources, {952201: 58001, 952202: 58001})
        self.assertEqual(result.provider_updates[58001]["furnitures"], [
            {"furniture_id": 952201, "num": 7, "give_num": 2},
            {"furniture_id": 952202, "num": 2, "give_num": 0},
        ])
        self.assertEqual(result.notifications, [])
        self.assertEqual(values[58001]["furnitures"], [
            {"furniture_id": 952201, "num": 4, "give_num": 2},
        ])

    def test_fragments_are_keyed_by_hero_and_report_absolute_item_balance(self):
        own, values = _own(), _values()
        result = grants.grant_rewards(own, values, [_reward(11066, 3)], _NOW)
        self.assertEqual(result.own["piece_list"], [{"id": 1066, "num": 5}])
        self.assertEqual(result.wallet_rewards, {})
        self.assertEqual(result.wallet_sources, {})
        self.assertEqual(result.notifications[0][2]["normal_items"], [
            {"id": 11066, "num": 5},
        ])

    def test_duplicate_permanent_skin_is_idempotent_and_not_compensated(self):
        own, values = _own(), _values()
        first = grants.grant_rewards(own, values, [_reward(104701)], _NOW)
        next_values = deepcopy(values)
        next_values[32009] = first.provider_updates[32009]
        second = grants.grant_rewards(first.own, next_values, [_reward(104701)], _NOW + 1)
        self.assertEqual(second.own, first.own)
        self.assertEqual(second.provider_updates, {})
        self.assertEqual(second.notifications, [])
        self.assertEqual(first.provider_updates[32009]["icon_list"], [
            {"id": 2110472, "lasted_time": 0, "obtain_time": _NOW},
        ])

    def test_permanent_selections_are_read_only_and_ignore_known_limited_assets(self):
        limited_skin = next(item_id for item_id, rule in rules.ITEM_RULES.items()
                            if rule["type"] == 8 and not rule["permanent"])
        limited_scene = next(item_id for item_id, rule in rules.ITEM_RULES.items()
                             if rule["type"] == 21 and not rule["permanent"])
        rewards = [_reward(104701), _reward(6000), _reward(limited_skin), _reward(limited_scene)]
        before = deepcopy(rewards)
        skins, scenes = grants.permanent_selections(rewards)
        self.assertEqual(skins, {1047: {104701}})
        self.assertEqual(scenes, {6000})
        self.assertEqual(rewards, before)

    def test_scene_item_persists_scene_cfg_id_and_not_item_wrapper_id(self):
        result = grants.grant_rewards(_own(), _values(), [_reward(6019)], _NOW)
        self.assertEqual(result.provider_updates[32009]["poster_background_list"], [
            {"id": 6017, "lasted_time": 0, "obtain_time": _NOW},
        ])
        self.assertEqual(result.notifications[0][2]["normal_items"], [
            {"id": 6019, "num": 1, "time_valid": 0},
        ])

    def test_permanent_skin_promotes_temporary_ownership_without_replacing_hero_data(self):
        own = _own()
        hero = {
            "hero_base_info": {"id": 1047, "level": 80, "star": 500, "exp": 9},
            "unlock": 1,
            "unlocked_skin": [{"skin_id": 104701, "time": _NOW + 300}],
            "custom_field": {"preserve": True},
        }
        own["hero_info_list"].append(hero)
        result = grants.grant_rewards(own, _values(), [_reward(104701)], _NOW)
        self.assertEqual(result.own["hero_info_list"][0]["unlock"], 1)
        self.assertEqual(result.own["hero_info_list"][0]["hero_base_info"]["level"], 80)
        self.assertEqual(result.own["hero_info_list"][0]["custom_field"], {"preserve": True})
        self.assertEqual(result.own["hero_info_list"][0]["unlocked_skin"], [
            {"skin_id": 104701, "time": 0},
        ])
        self.assertEqual(result.provider_updates[32009]["icon_list"], [
            {"id": 2110472, "lasted_time": 0, "obtain_time": _NOW},
        ])
        self.assertEqual(result.notifications[0][2]["normal_items"], [
            {"id": 104701, "num": 1, "time_valid": 0},
        ])

    def test_skin_and_profile_rewards_share_one_detached_provider_copy(self):
        own, values = _own(), _values()
        profile_before = deepcopy(values[32009])
        original_clone = grants.deepcopy
        profile_clones = []

        def tracked_clone(value):
            if type(value) is dict and set(profile_before).issubset(value):
                profile_clones.append(value)
            return original_clone(value)

        with patch.object(grants, "deepcopy", side_effect=tracked_clone):
            result = grants.grant_rewards(
                own, values, [_reward(104701), _reward(6000)], _NOW,
            )

        self.assertEqual(len(profile_clones), 1)
        self.assertEqual(values[32009], profile_before)
        profile = result.provider_updates[32009]
        self.assertEqual(profile["icon_list"], [
            {"id": 2110472, "lasted_time": 0, "obtain_time": _NOW},
        ])
        scene = rules.ITEM_RULES[6000]
        scene_field = grants._PROFILE_ROUTES[scene["type"]][0]
        scene_id = scene["scene_id"]
        self.assertEqual(profile[scene_field], [
            {"id": scene_id, "lasted_time": 0, "obtain_time": _NOW},
        ])
        profile["icon_list"][0]["id"] = 1
        self.assertEqual(values[32009], profile_before)

    def test_equipment_preflight_checks_uids_and_notifies_without_cloning_provider(self):
        from v5_server.business import h07_gear_rpc

        own, values = _own(), _values()
        values[13009]["equip_list"] = [{"equip_id": 101}]
        own_before, values_before = deepcopy(own), deepcopy(values)
        real_clone = h07_gear_rpc.clone_provider_value

        with patch.object(h07_gear_rpc, "clone_provider_value", wraps=real_clone) as clone:
            preflight = grants.grant_rewards(
                own, values, [_reward(540004)], _NOW, equipment_uids=[102],
                include_equipment_provider_update=False,
            )
        clone.assert_not_called()
        self.assertEqual(preflight.provider_updates, {})
        self.assertIsNot(preflight.own, own)
        self.assertEqual(values, values_before)
        self.assertEqual(own, own_before)
        self.assertEqual(
            preflight.notifications[0][2]["equip_list"][0]["equip_id"], 102,
        )

        published = grants.grant_rewards(
            own, values, [_reward(540004)], _NOW, equipment_uids=[102],
        )
        self.assertEqual(preflight.notifications, published.notifications)
        self.assertIsNot(published.provider_updates[13009], values[13009])
        self.assertEqual(len(published.provider_updates[13009]["equip_list"]), 2)
        shared = grants.grant_rewards(
            own, values, [_reward(540004)], _NOW, equipment_uids=[103],
            share_unchanged_own=True,
        )
        self.assertIs(shared.own, own)
        self.assertEqual(len(shared.provider_updates[13009]["equip_list"]), 2)
        copied_fragment = grants.grant_rewards(
            own, values, [_reward(11066)], _NOW, share_unchanged_own=True,
        )
        self.assertIsNot(copied_fragment.own, own)
        self.assertEqual(own["piece_list"], [{"id": 1066, "num": 2}])
        with self.assertRaisesRegex(ValueError, "equipment-uid-collision"):
            grants.grant_rewards(
                own, values, [_reward(540004)], _NOW, equipment_uids=[101],
                include_equipment_provider_update=False,
            )
        with self.assertRaisesRegex(ValueError, "equipment-provider-update-required"):
            grants.grant_rewards(
                own, values, [_reward(540004), _reward(1)], _NOW,
                equipment_uids=[102], include_equipment_provider_update=False,
            )

    def test_counts_uid_validation_and_expiring_rewards_fail_closed(self):
        self.assertEqual(grants.servant_reward_count([_reward(2540006, 2)]), 2)
        self.assertEqual(grants.equipment_reward_count([_reward(410001, 2)]), 2)
        own, values = _own(), _values()
        with self.assertRaisesRegex(ValueError, "equipment-uid-count-mismatch"):
            grants.grant_rewards(own, values, [_reward(410001)], _NOW)
        with self.assertRaisesRegex(ValueError, "servant-uid-collision"):
            grants.grant_rewards(
                own, {**values, 46011: {"servant_list": [
                    {"uid": 70001, "id": 2540006, "stage": 1, "is_locked": 0},
                ]}}, [_reward(2540006)], _NOW, servant_uids=(70001,),
            )
        with self.assertRaisesRegex(ValueError, "equipment-uid-count-mismatch"):
            grants.grant_rewards(own, values, [_reward(1)], _NOW, equipment_uids=(81001,))
        with self.assertRaisesRegex(ValueError, "servant-uid-count-mismatch"):
            grants.grant_rewards(own, values, [_reward(1)], _NOW, servant_uids=(70001,))
        with self.assertRaisesRegex(ValueError, "expiring-item"):
            grants.grant_rewards(own, values, [_reward(1010490205)], _NOW)
        self.assertIsNone(grants.wallet_provider(1010490205))

    def test_invalid_requests_and_overflow_leave_inputs_unchanged(self):
        own, values = _own(), _values()
        before_own, before_values = deepcopy(own), deepcopy(values)
        bad_requests = [
            [_reward(987654321)],
            [{"id": 1, "num": True}],
            [_reward(1, _UINT32_MAX + 1)],
        ]
        for rewards in bad_requests:
            with self.subTest(rewards=rewards), self.assertRaises(ValueError):
                grants.grant_rewards(own, values, rewards, _NOW)
        overflow_values = deepcopy(values)
        overflow_values[15009]["currency_list"][0]["num"] = _UINT32_MAX
        with self.assertRaisesRegex(ValueError, "wallet-balance-overflow"):
            grants.grant_rewards(own, overflow_values, [_reward(1)], _NOW)
        boolean_validity = deepcopy(values)
        boolean_validity[15009]["currency_list"][0]["time_valid"] = False
        with self.assertRaisesRegex(ValueError, "wallet-row-invalid"):
            grants.grant_rewards(own, boolean_validity, [_reward(1)], _NOW)
        with self.assertRaisesRegex(ValueError, "timestamp-invalid"):
            grants.grant_rewards(own, values, [_reward(1)], _UINT32_MAX + 1)
        self.assertEqual(own, before_own)
        self.assertEqual(values, before_values)

    def test_instance_count_is_bounded(self):
        with self.assertRaisesRegex(ValueError, "instance-count-limit"):
            grants.equipment_reward_count([_reward(410001, 257)])
        with self.assertRaisesRegex(ValueError, "instance-count-limit"):
            grants.servant_reward_count([_reward(2540006, 257)])


if __name__ == "__main__":
    unittest.main()
