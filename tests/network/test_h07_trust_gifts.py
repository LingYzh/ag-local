import unittest

from v5_server.business.h07_trust_gifts import (
    FURNITURE_REWARD_IDS,
    RULES_SHA256,
    SOURCE_SHA256,
    _STUDY_STAGE_BY_HERO,
    supported_hero_ids,
    supported_item_ids,
    trust_gift,
    trust_upgrade,
)


class TrustGiftTests(unittest.TestCase):
    def test_current_bundle_metadata_is_complete_and_stable(self):
        self.assertEqual(SOURCE_SHA256["bundle"], "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019")
        self.assertEqual(
            SOURCE_SHA256["OFFICIAL_ROLE_DETAIL_CAPTURE"],
            "94971e1304aa2c6541379e223113a777a27ba4c9139cc030406cc1ddd6f22d11",
        )
        self.assertEqual(len(RULES_SHA256), 64)
        self.assertEqual(len(supported_hero_ids()), 27)
        self.assertEqual(len(supported_item_ids()), 68)
        self.assertTrue({30012, 30013, 30014, 30015}.issubset(supported_item_ids()))
        self.assertTrue({50001, 50036, 50039, 50066}.issubset(supported_item_ids()))
        self.assertNotIn(50037, supported_item_ids())
        self.assertEqual(len(FURNITURE_REWARD_IDS), 25)
        self.assertIn(950037, FURNITURE_REWARD_IDS)
        self.assertEqual(SOURCE_SHA256["BackHomeFurniture.lua"],
                         "6f8b6ba1c60a1c3256e0793a88d49fa822d24230d32f3b6f4ac1b758e4199e5a")

    def test_study_stage_ids_match_every_pinned_hero_cfg_row(self):
        expected_hero_ids = {
            1011, 1019, 1022, 1028, 1033, 1039, 1041, 1048, 1049, 1050,
            1066, 1075, 1081, 1084, 1093, 1095, 1099, 1111, 1119, 1127,
            1133, 1139, 1148, 1150, 1184, 1199, 1284,
        }
        expected_stage_map = {hero_id: 4030000 + hero_id for hero_id in expected_hero_ids}
        self.assertEqual(_STUDY_STAGE_BY_HERO, expected_stage_map)

    def test_subtype1_mood_rate_is_applied_per_unit(self):
        trust = {"level": 1, "exp": 0, "mood": 3, "relation": {"tier_list": [1]}}
        updated = trust_gift(1095, trust, [{"id": 50048, "num": 1}])
        self.assertEqual(updated["exp"], 26)
        self.assertEqual(updated["relation"], trust["relation"])
        self.assertIsNot(updated, trust)
        self.assertIsNot(updated["relation"], trust["relation"])
        self.assertEqual(trust["exp"], 0)

    def test_subtype2_and_subtype1_exp_sum_then_clamp_to_level_cap(self):
        trust = {"level": 1, "exp": 1490, "mood": 3, "extension": ["keep"]}
        updated = trust_gift(
            1095,
            trust,
            [{"id": 30012, "num": 1}, {"id": 50048, "num": 1}],
        )
        self.assertEqual(updated["exp"], 1500)
        self.assertEqual(updated["extension"], ["keep"])
        self.assertEqual(trust["exp"], 1490)

    def test_large_batch_is_clamped_without_rewriting_input(self):
        trust = {"level": 1, "exp": 130, "mood": 3, "relation": {"nested": [1]}}
        items = [{"id": 30013, "num": 14}]
        updated = trust_gift(1095, trust, items)
        self.assertEqual(updated["exp"], 1500)
        self.assertEqual(trust["exp"], 130)
        self.assertEqual(items, [{"id": 30013, "num": 14}])

    def test_full_exp_and_max_level_reject_instead_of_swallowing_items(self):
        with self.assertRaisesRegex(ValueError, "^trust-exp-full$"):
            trust_gift(1095, {"level": 1, "exp": 1500, "mood": 1}, [{"id": 50048, "num": 1}])
        with self.assertRaisesRegex(ValueError, "^trust-level-max$"):
            trust_gift(1095, {"level": 5, "exp": 0, "mood": 1}, [{"id": 30015, "num": 1}])

    def test_gift_rejects_malformed_or_unsupported_inputs(self):
        invalid_batches = [
            [],
            [{"id": 50048, "num": 0}],
            [{"id": 50048, "num": True}],
            [{"id": 50048, "num": 1}, {"id": 50048, "num": 2}],
            [{"id": 50037, "num": 1}],
            [{"id": 1, "num": 1}],
            [{"id": 50048, "num": 1, "extra": 1}],
        ]
        for items in invalid_batches:
            with self.subTest(items=items), self.assertRaises(ValueError):
                trust_gift(1095, {"level": 1, "exp": 0, "mood": 1}, items)

        with self.assertRaisesRegex(ValueError, "^trust-hero-id$"):
            trust_gift(True, {"level": 1, "exp": 0, "mood": 1}, [{"id": 50048, "num": 1}])
        with self.assertRaisesRegex(ValueError, "^trust-hero-unsupported$"):
            trust_gift(999999, {"level": 1, "exp": 0, "mood": 1}, [{"id": 50048, "num": 1}])

    def test_subtype2_gifts_follow_current_level_gift_list(self):
        with self.assertRaisesRegex(ValueError, "^trust-item-level$"):
            trust_gift(1095, {"level": 1, "exp": 0, "mood": 1}, [{"id": 30015, "num": 1}])
        with self.assertRaisesRegex(ValueError, "^trust-item-level$"):
            trust_gift(1095, {"level": 2, "exp": 0, "mood": 1}, [{"id": 30012, "num": 1}])
        self.assertEqual(
            trust_gift(1095, {"level": 2, "exp": 0, "mood": 1}, [{"id": 30013, "num": 1}])["exp"],
            80,
        )


class TrustUpgradeTests(unittest.TestCase):
    @staticmethod
    def _hero(hero_id, clear_times=0):
        return {"hero_base_info": {"id": hero_id}, "clear_times": clear_times}

    @staticmethod
    def _level1_context(hero_id, *, teaching_clear_times, feed_total, archive_id=None):
        archive_id = hero_id if archive_id is None else archive_id
        return {
            47003: {
                "hero_teaching_list": [
                    {
                        "hero_id": hero_id,
                        "stage_list": [
                            {"id": 4030000 + hero_id, "clear_times": teaching_clear_times}
                        ],
                    }
                ]
            },
            58001: {
                "backhome_hero": [
                    {"archives_id": archive_id, "total_feed_times": feed_total}
                ]
            },
        }

    def test_level1_requires_teaching_clear_times_greater_than_zero(self):
        trust = {"level": 1, "exp": 1500, "mood": 1, "relation": {"x": [3]}}
        context = self._level1_context(1095, teaching_clear_times=0, feed_total=1)
        with self.assertRaisesRegex(ValueError, "^trust-condition-unmet$"):
            trust_upgrade(1095, self._hero(1095), {}, trust, context=context)

        context = self._level1_context(1095, teaching_clear_times=1, feed_total=1)
        updated, rewards = trust_upgrade(1095, self._hero(1095), {}, trust, context=context)
        self.assertEqual(updated["level"], 2)
        self.assertEqual(updated["exp"], 0)
        self.assertEqual(updated["relation"], trust["relation"])
        self.assertIsNot(updated["relation"], trust["relation"])
        self.assertEqual(rewards, [{"id": 1, "num": 50}])
        self.assertEqual(trust["level"], 1)

    def test_missing_required_provider_does_not_default_to_success(self):
        trust = {"level": 1, "exp": 1500, "mood": 1}
        with self.assertRaisesRegex(ValueError, "^trust-state-unavailable$"):
            trust_upgrade(1095, self._hero(1095), {}, trust, context={58001: {"backhome_hero": []}})

    def test_teaching_rows_are_fully_scanned_for_duplicate_stage_ids(self):
        context = self._level1_context(1095, teaching_clear_times=1, feed_total=1)
        context[47003]["hero_teaching_list"][0]["stage_list"].append(
            {"id": 4031095, "clear_times": 1}
        )
        with self.assertRaisesRegex(ValueError, "^trust-state-ambiguous$"):
            trust_upgrade(
                1095,
                self._hero(1095),
                {},
                {"level": 1, "exp": 1500, "mood": 1},
                context=context,
            )

    def test_level2_proficiency_and_dorm_threshold_use_greater_or_equal(self):
        trust = {"level": 2, "exp": 1700, "mood": 1}
        with self.assertRaisesRegex(ValueError, "^trust-condition-unmet$"):
            trust_upgrade(
                1095,
                self._hero(1095, clear_times=19),
                {},
                trust,
                context={58001: {"backhome_hero": [{"archives_id": 1095, "total_feed_times": 2}]}},
            )

        updated, rewards = trust_upgrade(
            1095,
            self._hero(1095, clear_times=20),
            {},
            trust,
            context={58001: {"backhome_hero": [{"archives_id": 1095, "total_feed_times": 2}]}},
        )
        self.assertEqual(updated["level"], 3)
        self.assertEqual(rewards, [{"id": 1, "num": 80}])

    def test_dorm_alias_matches_archive_id_and_rejects_duplicates(self):
        trust = {"level": 2, "exp": 1700, "mood": 1}
        context = {58001: {"backhome_hero": [{"archives_id": 1011, "total_feed_times": 2}]}}
        updated, rewards = trust_upgrade(1111, self._hero(1111, 20), {}, trust, context=context)
        self.assertEqual(updated["level"], 3)
        self.assertEqual(rewards, [{"id": 1, "num": 80}])

        context[58001]["backhome_hero"].append({"archives_id": 1011, "total_feed_times": 2})
        with self.assertRaisesRegex(ValueError, "^trust-state-ambiguous$"):
            trust_upgrade(1111, self._hero(1111, 20), {}, trust, context=context)

    def test_exp_threshold_and_level4_reward_conditions(self):
        with self.assertRaisesRegex(ValueError, "^trust-exp-required$"):
            trust_upgrade(
                1095,
                self._hero(1095, 50),
                {},
                {"level": 3, "exp": 2299, "mood": 1},
                context={58001: {"backhome_hero": [{"archives_id": 1095, "total_feed_times": 3}]}},
            )

        level4_context = {58001: {"backhome_hero": [{"archives_id": 1095, "total_feed_times": 4}]}}
        with self.assertRaisesRegex(ValueError, "^trust-condition-unmet$"):
            trust_upgrade(
                1095,
                self._hero(1095, 99),
                {},
                {"level": 4, "exp": 2500, "mood": 1},
                context=level4_context,
            )
        updated, rewards = trust_upgrade(
            1095,
            self._hero(1095, 100),
            {},
            {"level": 4, "exp": 2500, "mood": 1},
            context=level4_context,
        )
        self.assertEqual(updated["level"], 5)
        self.assertEqual(updated["exp"], 0)
        self.assertEqual(rewards, [{"id": 950037, "num": 1}])

    def test_level4_reward_allowlist_covers_only_verified_furniture_ids(self):
        from v5_server.business.h07_trust_gifts import _LEVEL4_REWARD_BY_HERO, _HERO_ARCHIVE_IDS

        configured_ids = {
            reward_id
            for reward_id, _ in _LEVEL4_REWARD_BY_HERO.values()
            if reward_id != 1
        }
        self.assertIn(950037, configured_ids)
        self.assertEqual(FURNITURE_REWARD_IDS, configured_ids)

        for hero_id, (reward_id, reward_num) in _LEVEL4_REWARD_BY_HERO.items():
            context = {
                58001: {
                    "backhome_hero": [
                        {"archives_id": _HERO_ARCHIVE_IDS[hero_id], "total_feed_times": 4}
                    ]
                }
            }
            arguments = (
                hero_id,
                self._hero(hero_id, 100),
                {},
                {"level": 4, "exp": 2500},
            )
            if reward_id == 1 or reward_id in FURNITURE_REWARD_IDS:
                updated, rewards = trust_upgrade(*arguments, context=context)
                self.assertEqual(updated["level"], 5, hero_id)
                self.assertEqual(rewards, [{"id": reward_id, "num": reward_num}], hero_id)
            else:
                with self.subTest(hero_id=hero_id, reward_id=reward_id):
                    with self.assertRaisesRegex(ValueError, "^trust-upgrade-reward-state-unavailable$"):
                        trust_upgrade(*arguments, context=context)

    def test_malformed_state_and_hero_mismatch_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "^trust-hero-mismatch$"):
            trust_upgrade(
                1095,
                self._hero(1093, 20),
                {},
                {"level": 2, "exp": 1700},
                context={58001: {"backhome_hero": [{"archives_id": 1095, "total_feed_times": 2}]}},
            )

        with self.assertRaisesRegex(ValueError, "^trust-state-ambiguous$"):
            trust_upgrade(
                1095,
                self._hero(1095),
                {},
                {"level": 1, "exp": 1500},
                context={47003: {}, "47003": {}},
            )

    def test_max_level_has_no_upgrade_or_reward(self):
        with self.assertRaisesRegex(ValueError, "^trust-level-max$"):
            trust_upgrade(1095, self._hero(1095), {}, {"level": 5, "exp": 0})

    def test_known_currency_reward_can_reach_level_five(self):
        updated, rewards = trust_upgrade(
            1184, self._hero(1184, 100), {}, {"level": 4, "exp": 2500},
            context={58001: {"backhome_hero": [{"archives_id": 1084, "total_feed_times": 4}]}},
        )
        self.assertEqual(updated["level"], 5)
        self.assertEqual(updated["exp"], 0)
        self.assertEqual(rewards, [{"id": 1, "num": 800}])


if __name__ == "__main__":
    unittest.main()
