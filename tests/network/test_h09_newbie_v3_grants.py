from __future__ import annotations

from copy import deepcopy
import unittest

from v5_server.business import h08_hero_choice
from v5_server.business import h08_hero_choice_rules
from v5_server.business import h07_hero_fragment_exchange
from v5_server.business import h09_newbie_v3_data as data
from v5_server.business import h09_newbie_v3_grants as newbie_grants


_NOW = 1_793_000_000
_UID_EXISTING = 7001
_UID_NEW = 7002


def _own() -> dict:
    return {
        "hero_info_list": [],
        "piece_list": [],
        "proposal_list": [],
        "archives": [],
        "favorites": [],
    }


def _values() -> dict:
    return {
        10503: {"timestamp": _NOW},
        12009: {"hero_num": 57},
        13009: {"equip_list": []},
        15009: {"currency_list": [{"id": 5, "num": 3}]},
        17009: {"material_list": []},
        32009: {
            "icon_list": [],
            "icon_frame_list": [],
            "all_sticker_list": [],
            "all_background_list": [],
            "poster_background_list": [],
            "tag_info_list": [],
            "information_background_list": [],
            "all_foreground_list": [],
            "chat_bubble_list": [],
        },
        46011: {"servant_list": [{
            "uid": _UID_EXISTING,
            "id": 2540999,
            "stage": 1,
            "is_locked": 0,
        }]},
        58001: {"furnitures": []},
    }


def _configured_groups() -> list[list[dict[str, int]]]:
    groups = [data.get_sign_reward(slot) for slot in data.SIGN_SLOT_NUMBERS]
    groups.extend(data.get_level_reward(level) for level in data.LEVEL_TIERS)
    groups.extend(data.get_progress_reward(tier) for tier in data.PROGRESS_TIER_IDS)
    return groups


class H09NewbieV3GrantTests(unittest.TestCase):
    def test_first_hero_uses_original_acquisition_rights_and_notifications(self) -> None:
        own, values = _own(), _values()
        before_own, before_values = deepcopy(own), deepcopy(values)
        expected = h08_hero_choice.first_hero_acquisition(own, values, 1037, _NOW)

        result = newbie_grants.grant_claim(
            own, values, data.get_sign_reward(1), _NOW,
        )

        self.assertEqual(set(result), {
            "own", "provider_updates", "wallet_rewards", "notifications", "reward_list",
        })
        self.assertEqual(result["own"], expected.own)
        self.assertEqual(result["provider_updates"], expected.provider_updates)
        self.assertNotIn(59001, result["provider_updates"])
        hero = next(row for row in result["own"]["hero_info_list"]
                    if row["hero_base_info"]["id"] == 1037)
        self.assertEqual(hero["unlock"], 1)
        self.assertEqual(result["reward_list"], [{"id": 1037, "num": 1}])
        self.assertIn((14007, "p14_pb.sc_14007", {"hero": hero}), result["notifications"])
        self.assertIn((17023, "p17_pb.sc_17023", {
            "normal_items": [{"id": 1037, "num": 1}],
        }), result["notifications"])
        self.assertEqual(own, before_own)
        self.assertEqual(values, before_values)

    def test_repeat_hero_becomes_exactly_18_fragments(self) -> None:
        own, values = _own(), _values()
        first = newbie_grants.grant_claim(
            own, values, data.get_sign_reward(1), _NOW,
        )
        repeat_values = deepcopy(values)
        repeat_values.update(deepcopy(first["provider_updates"]))
        repeat_own = deepcopy(first["own"])
        before_own, before_values = deepcopy(repeat_own), deepcopy(repeat_values)

        result = newbie_grants.grant_claim(
            repeat_own, repeat_values, data.get_sign_reward(1), _NOW + 1,
        )

        self.assertEqual(result["reward_list"], [{"id": 11037, "num": 18}])
        self.assertEqual(result["own"]["piece_list"], [{"id": 1037, "num": 18}])
        self.assertEqual(result["notifications"], [(17023, "p17_pb.sc_17023", {
            "normal_items": [{"id": 11037, "num": 18}],
        })])
        self.assertEqual(repeat_own, before_own)
        self.assertEqual(repeat_values, before_values)

    def test_preexisting_fragment_balance_increments_by_exactly_18(self) -> None:
        own, values = _own(), _values()
        first = newbie_grants.grant_claim(
            own, values, data.get_sign_reward(1), _NOW,
        )
        duplicate_own = deepcopy(first["own"])
        duplicate_values = deepcopy(values)
        duplicate_values.update(deepcopy(first["provider_updates"]))
        duplicate_own["piece_list"] = [{"id": 1037, "num": 7}]

        result = newbie_grants.grant_claim(
            duplicate_own, duplicate_values, data.get_sign_reward(1), _NOW + 1,
        )

        self.assertEqual(result["own"]["piece_list"], [{"id": 1037, "num": 25}])
        self.assertEqual(result["reward_list"], [{"id": 11037, "num": 18}])

    def test_all_configured_sign_heroes_use_their_frozen_fragment_mapping(self) -> None:
        for slot in data.SIGN_SLOT_NUMBERS:
            rewards = data.get_sign_reward(slot)
            hero_id = rewards[0]["id"]
            if hero_id not in data.SIGN_HERO_ITEM_IDS:
                continue
            with self.subTest(slot=slot, hero_id=hero_id):
                own, values = _own(), _values()
                first = newbie_grants.grant_claim(own, values, rewards, _NOW)
                duplicate_values = deepcopy(values)
                duplicate_values.update(deepcopy(first["provider_updates"]))

                result = newbie_grants.grant_claim(
                    first["own"], duplicate_values, rewards, _NOW + 1,
                )

                fragment_id = h07_hero_fragment_exchange.HERO_FRAGMENT_RULES[hero_id][2]
                self.assertEqual(result["reward_list"], [
                    {"id": fragment_id, "num": 18},
                ])
                self.assertEqual(result["own"]["piece_list"], [{
                    "id": hero_id, "num": 18,
                }])

    def test_distinct_first_heroes_merge_profile_and_archive_state(self) -> None:
        own, values = _own(), _values()
        before_own, before_values = deepcopy(own), deepcopy(values)

        first = newbie_grants.grant_claim(
            own, values, data.get_sign_reward(1), _NOW,
        )
        followup_values = deepcopy(values)
        followup_values.update(deepcopy(first["provider_updates"]))
        result = newbie_grants.grant_claim(
            first["own"], followup_values, data.get_sign_reward(5), _NOW + 1,
        )

        heroes = result["own"]["hero_info_list"]
        self.assertEqual({row["hero_base_info"]["id"] for row in heroes}, {1037, 1011})
        self.assertTrue(all(row["unlock"] == 1 for row in heroes))
        portraits = {row["id"] for row in result["provider_updates"][32009]["icon_list"]}
        self.assertEqual(portraits, {
            h08_hero_choice_rules.DEFAULT_PORTRAITS[1037],
            h08_hero_choice_rules.DEFAULT_PORTRAITS[1011],
        })
        self.assertEqual(first["reward_list"], [{"id": 1037, "num": 1}])
        self.assertEqual(result["reward_list"], [{"id": 1011, "num": 1}])
        combined_notifications = first["notifications"] + result["notifications"]
        self.assertEqual(len([note for note in combined_notifications if note[0] == 14007]), 2)
        self.assertTrue(result["own"]["archives"])
        self.assertEqual(own, before_own)
        self.assertEqual(values, before_values)

    def test_ordinary_wallet_reward_uses_original_delta_route(self) -> None:
        own, values = _own(), _values()

        result = newbie_grants.grant_claim(
            own, values, data.get_sign_reward(2), _NOW,
        )

        self.assertEqual(result["reward_list"], [{"id": 5, "num": 10}])
        self.assertEqual(result["wallet_rewards"], {5: 10})
        self.assertEqual(result["own"]["piece_list"], [])
        self.assertNotIn(15009, result["provider_updates"])
        self.assertNotIn(17009, result["provider_updates"])

    def test_level_60_servant_uid_conflict_rejection_and_external_uid_success(self) -> None:
        own, values = _own(), _values()
        rewards = data.get_level_reward(60)
        before_own, before_values, before_rewards = (
            deepcopy(own), deepcopy(values), deepcopy(rewards),
        )

        with self.assertRaises(ValueError):
            newbie_grants.grant_claim(
                own, values, rewards, _NOW, servant_uids=(_UID_EXISTING,),
            )
        self.assertEqual(own, before_own)
        self.assertEqual(values, before_values)
        self.assertEqual(rewards, before_rewards)

        result = newbie_grants.grant_claim(
            own, values, rewards, _NOW, servant_uids=(_UID_NEW,),
        )
        self.assertEqual(result["reward_list"], [{"id": 2540999, "num": 1}])
        self.assertEqual(result["provider_updates"][46011]["servant_list"][-1], {
            "uid": _UID_NEW, "id": 2540999, "stage": 1, "is_locked": 0,
        })
        self.assertEqual(result["notifications"], [(17023, "p17_pb.sc_17023", {
            "weapon_list": [{"uid": _UID_NEW, "item": {"id": 2540999, "num": 1}}],
        })])
        self.assertEqual(own, before_own)
        self.assertEqual(values, before_values)

    def test_every_current_configuration_row_uses_existing_grant_routes(self) -> None:
        for index, rewards in enumerate(_configured_groups()):
            with self.subTest(index=index, rewards=rewards):
                own, values = _own(), _values()
                uid = (_UID_NEW,) if rewards == data.get_level_reward(60) else ()
                before_own, before_values = deepcopy(own), deepcopy(values)

                result = newbie_grants.grant_claim(
                    own, values, rewards, _NOW, servant_uids=uid,
                )

                self.assertTrue(result["reward_list"])
                self.assertEqual(own, before_own)
                self.assertEqual(values, before_values)

    def test_bad_rewards_and_uid_count_errors_leave_inputs_unchanged(self) -> None:
        cases = (
            ([{"id": 5, "num": True}], ()),
            ([{"id": 9999999, "num": 1}], ()),
            ([{"id": 5, "num": 11}], ()),
            ([[{"id": 5, "num": 10}]], ()),
            ([{"id": 5, "num": 10}, {"id": 5, "num": 10}], ()),
            ([data.get_sign_reward(2)] * 27, ()),
        )
        for rewards, servant_uids in cases:
            with self.subTest(rewards=rewards, servant_uids=servant_uids):
                own, values = _own(), _values()
                before_own, before_values, before_rewards = (
                    deepcopy(own), deepcopy(values), deepcopy(rewards),
                )
                with self.assertRaises(ValueError):
                    newbie_grants.grant_claim(
                        own, values, rewards, _NOW, servant_uids=servant_uids,
                    )
                self.assertEqual(own, before_own)
                self.assertEqual(values, before_values)
                self.assertEqual(rewards, before_rewards)

    def test_level_60_uid_count_mismatch_leaves_inputs_unchanged(self) -> None:
        for servant_uids in ((), (_UID_NEW, _UID_EXISTING)):
            with self.subTest(servant_uids=servant_uids):
                own, values = _own(), _values()
                rewards = data.get_level_reward(60)
                before_own, before_values, before_rewards = (
                    deepcopy(own), deepcopy(values), deepcopy(rewards),
                )
                with self.assertRaises(ValueError):
                    newbie_grants.grant_claim(
                        own, values, rewards, _NOW, servant_uids=servant_uids,
                    )
                self.assertEqual(own, before_own)
                self.assertEqual(values, before_values)
                self.assertEqual(rewards, before_rewards)


if __name__ == "__main__":
    unittest.main()
