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
NETWORK_TESTS = ROOT / "tests" / "network"
for path in (ROOT, NETWORK_TESTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_h07_role_collection_rpc as role_fixtures
from v5_server.business import h07_gear_rpc as gear
from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business import h07_settings_store as settings_store
from v5_server.business import h08_achievement as achievement
from v5_server.business import h08_achievement_rules as achievement_rules
from v5_server.business import h08_profile
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import InitializationError, OwnAccountConnection
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_NOW = 1_800_000_000
_ACHIEVEMENT_JSON = ROOT / "qa" / "h08-business-expansion-20261025" / "achievement" / "achievement-cfg-full.json"
_SCHEMA_PATH = (
    ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
)


def _rule_modules():
    return tuple(module for module in gear.modules() if module is not achievement) + (achievement,)


def _hall_provider(*, ready: dict[int, int] | None = None,
                   claimed: set[int] | None = None,
                   story_line: list[int] | None = None) -> dict:
    ready = {} if ready is None else ready
    claimed = set() if claimed is None else claimed
    rows = []
    for achievement_id, rule in sorted(achievement_rules.ACHIEVEMENT_RULES.items()):
        rows.append({
            "id": achievement_id,
            "progress": ready.get(achievement_id, 0),
            "complete_flag": 1 if achievement_id in claimed else 0,
            "achieve_time": 77 if achievement_id in claimed else 0,
        })
    return {"achievement_list": rows,
            "story_line": list([1, 2, 3, 4, 5, 6] if story_line is None else story_line)}


def _values(*, ready: dict[int, int] | None = None,
            claimed: set[int] | None = None,
            story_line: list[int] | None = None,
            frames: list[dict] | None = None) -> dict:
    return {
        14009: {"hero_info_list": []},
        15009: {"currency_list": [{"id": 1, "num": 100}, {"id": 33, "num": 600}]},
        17009: {"material_list": []},
        28001: {"assignment_list": []},
        53001: _hall_provider(ready=ready, claimed=claimed, story_line=story_line),
        32009: {
            "icon_frame_list": deepcopy(frames or []),
            "icon_frame": 0,
            "icon": 1,
            "information_background_id": 0,
            "chat_bubble": 0,
            "used_tag_list": [],
            "heroes": [],
            "sign": "",
            "sticker_show_info": [],
            "sticker_background": 0,
        },
    }


def _own_with_heroes(heroes: list[tuple[int, int]]) -> dict:
    return {"hero_info_list": [
        {"unlock": 1, "hero_base_info": {"id": hero_id, "level": level}}
        for hero_id, level in heroes
    ]}


def _owned_progress_hero(hero_id: int, *, star: int | None = None,
                         break_level: int | None = None,
                         skill: list[dict] | None = None,
                         intensify: object = None,
                         unlock: int = 1) -> dict:
    base = {"id": hero_id}
    if star is not None:
        base["star"] = star
    if break_level is not None:
        base["break_level"] = break_level
    if skill is not None:
        base["skill"] = deepcopy(skill)
    if intensify is not None:
        base["skill_intensify_attribute_list"] = deepcopy(intensify)
    return {"unlock": unlock, "hero_base_info": base}


class AchievementRulesTests(unittest.TestCase):
    def test_full_static_rules_and_source_hashes_match_pinned_config(self):
        raw = _ACHIEVEMENT_JSON.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "392b794381f76963f3aa0befa72ad5fadb81b2c93a4c3337f291e416458a8d1f")
        document = json.loads(raw.decode("utf-8"))
        expected = {
            row["id"]: {key: row[key] for key in ("need", "condition", "parameter", "reward")}
            for row in document["data"].values()
            if type(row) is dict and type(row.get("id")) is int
        }
        self.assertEqual(achievement_rules.ACHIEVEMENT_RULES, expected)
        self.assertEqual(len(achievement_rules.ACHIEVEMENT_RULES), 478)
        self.assertEqual(achievement_rules.computed_rules_sha256(), achievement_rules.RULES_SHA256)
        self.assertEqual(achievement.RULES_SHA256, achievement_rules.RULES_SHA256)
        self.assertEqual(len(achievement_rules.HERO_RACE), 122)
        self.assertEqual(set(achievement_rules.HERO_RACE.values()), {1, 2, 3, 4, 5, 9})
        self.assertEqual(achievement_rules.STORY_UNLOCK_POINTS,
                         {1: 100, 2: 200, 3: 300, 4: 400, 5: 500, 6: 600})
        self.assertEqual(set(achievement_rules.DERIVED_CONDITION_POLICIES),
                         {105, 106, 109, 110})

    def test_supported_reward_boundary_covers_all_frozen_rows(self):
        supported, unsupported = [], []
        for achievement_id, rule in achievement_rules.ACHIEVEMENT_RULES.items():
            try:
                achievement._reward_groups(rule["reward"])
            except ValueError:
                unsupported.append(achievement_id)
            else:
                supported.append(achievement_id)
        self.assertEqual((len(supported), len(unsupported)), (478, 0))
        self.assertEqual(achievement_rules.FRAME_REWARD_ITEMS,
                         frozenset({2026, 2722, 2723, 2724, 2726, 2936}))
        self.assertEqual(set(achievement_rules.ASSET_REWARD_ROUTES), {
            3002, 3003, 3004, 3005, 3006, 3007, 3008, 3009,
            3010, 3011, 3016, 3020, 4001, 7026, 8019, 9014,
        })
        for item_id, provider_id in achievement_rules.WALLET_PROVIDERS.items():
            self.assertIn(provider_id, {15009, 17009})
            self.assertNotIn(item_id, achievement_rules.FRAME_REWARD_ITEMS)


class AchievementProjectorTests(unittest.TestCase):
    def test_typed_101_102_metrics_advance_without_claiming_or_lowering(self):
        values = _values(ready={10410: 2, 15303: 5})
        next(row for row in values[53001]["achievement_list"] if row["id"] == 10410)["achieve_time"] = 77
        heroes = []
        race_nine = [hero_id for hero_id, race in achievement_rules.HERO_RACE.items() if race == 9]
        self.assertGreaterEqual(len(race_nine), 12)
        level100 = set(race_nine[:3])
        heroes.extend((hero_id, 100 if hero_id in level100 else 1) for hero_id in race_nine[:12])
        own = _own_with_heroes(heroes)
        before = deepcopy(values[53001])

        advanced = achievement.advance_provider(values, own, _NOW)
        rows = {row["id"]: row for row in advanced["achievement_list"]}
        self.assertEqual(rows[15303]["progress"], 12)
        self.assertEqual(rows[15303]["achieve_time"], _NOW)
        self.assertEqual(rows[10410]["progress"], 3)
        self.assertEqual(rows[10410]["achieve_time"], 77)
        self.assertEqual(rows[10410]["complete_flag"], 0)
        self.assertEqual(values[53001], before)

    def test_105_star_and_106_base_skill_metrics_use_only_proven_fields(self):
        first_three = [
            hero_id for hero_id, config in achievement.growth_rules.HERO_RULES.items()
            if len(config["skills"]) > 5
        ][:3]
        heroes = []
        for index, hero_id in enumerate(first_three):
            skills = achievement.growth_rules.HERO_RULES[hero_id]["skills"]
            levels = [5, 5, 5, 5, 5]
            rows = [
                {"skill_id": skill_id, "skill_level": level}
                for skill_id, level in zip(skills[:5], levels, strict=True)
            ]
            rows.append({"skill_id": skills[5], "skill_level": 35})
            if index == 0:
                rows.extend([{"skill_id": 0, "skill_level": 0},
                             {"skill_id": 0, "skill_level": 0}])
            heroes.append(_owned_progress_hero(
                hero_id, star=300 if index == 0 else 0,
                break_level=600 if index == 1 else 0,
                skill=rows, intensify=[{"index": 1, "level": 999}],
            ))
        heroes.append(_owned_progress_hero(999999, star=600, break_level=600))
        heroes.append(_owned_progress_hero(999998, star=600, unlock=0))
        own = {"hero_info_list": heroes}
        values = _values(ready={10502: 4, 10901: 4})
        advanced = achievement.advance_provider(values, own, _NOW)
        rows = {row["id"]: row for row in advanced["achievement_list"]}
        # The unknown-id row is still a present unlocked hero, so condition 105
        # can safely count its typed star field without importing hero config.
        self.assertEqual(rows[10501]["progress"], 2)
        self.assertEqual(rows[10501]["achieve_time"], _NOW)
        self.assertEqual(rows[10502]["progress"], 4)
        self.assertEqual(rows[10901]["progress"], 4)
        self.assertEqual(rows[10902]["progress"], 3)
        self.assertEqual(rows[11001]["progress"], 0)

    def test_109_archive_favor_counts_canonical_owned_archives_from_exp(self):
        hero_ids = [1011, 1111, 1211, 1019, 1119, 1027, 1127]
        own = {
            "hero_info_list": [
                {"unlock": 1, "hero_base_info": {"id": hero_id}}
                for hero_id in hero_ids
            ],
            "archives": [
                {"archive_id": 1011, "exp": 1000},
                {"archive_id": 1019, "exp": 599},
                {"archive_id": 1027, "exp": 300},
            ],
        }
        values = _values(ready={11802: 2, 11804: 10, 11901: 0}, claimed={11802})
        rows_before = {row["id"]: row for row in values[53001]["achievement_list"]}
        rows_before[11802]["achieve_time"] = 77

        advanced = achievement.advance_provider(values, own, _NOW)
        rows = {row["id"]: row for row in advanced["achievement_list"]}
        # The alternate forms share three canonical archive records; form rows
        # do not inflate the count. EXP uses the pinned 100/300/600/1000 bands.
        self.assertEqual(rows[11801]["progress"], 3)
        self.assertEqual(rows[11802]["progress"], 3)
        self.assertEqual(rows[11802]["achieve_time"], 77)
        self.assertEqual(rows[11802]["complete_flag"], 1)
        self.assertEqual(rows[11803]["progress"], 3)
        self.assertEqual(rows[11901]["progress"], 1)
        self.assertEqual(rows[11901]["achieve_time"], _NOW)
        self.assertEqual(rows[11902]["progress"], 1)
        self.assertEqual(rows[11804]["progress"], 10)

    def test_109_missing_archive_state_preserves_progress_and_malformed_state_fails(self):
        own = _own_with_heroes([(1011, 1)])
        values = _values(ready={11801: 4})
        advanced = achievement.advance_provider(values, own, _NOW)
        before_rows = {row["id"]: row for row in values[53001]["achievement_list"]}
        after_rows = {row["id"]: row for row in advanced["achievement_list"]}
        self.assertEqual(after_rows[11801], before_rows[11801])
        self.assertEqual(after_rows[11901], before_rows[11901])

        malformed = deepcopy(own)
        malformed["archives"] = [{"archive_id": 1011, "exp": "1000"}]
        with self.assertRaisesRegex(ValueError, "achievement-archive-state-invalid"):
            achievement.advance_provider(values, malformed, _NOW)

    def test_110_proficiency_uses_owned_hero_row_clear_times_and_preserves_seed_state(self):
        own = {
            "hero_info_list": [
                {"unlock": 1, "hero_base_info": {"id": 1011, "clear_times": 1000},
                 "clear_times": 30, "trust": {"level": 5}},
                {"unlock": 1, "hero_base_info": {"id": 1012}, "clear_times": 100},
                {"unlock": 1, "hero_base_info": {"id": 1013}, "clear_times": 100},
                {"unlock": 1, "hero_base_info": {"id": 1015}, "clear_times": 29},
            ],
            # Chapter progress is a separate provider and cannot substitute for
            # the hero row's mastery field.
            "user_chapter_list": [{"id": 1030007, "clear_times": 999}],
        }
        values = _values(ready={11601: 1, 11702: 3}, claimed={11601})
        row_by_id = {row["id"]: row for row in values[53001]["achievement_list"]}
        row_by_id[11601]["achieve_time"] = 77
        row_by_id[11702]["achieve_time"] = 91

        advanced = achievement.advance_provider(values, own, _NOW)
        rows = {row["id"]: row for row in advanced["achievement_list"]}
        self.assertEqual(rows[11601]["progress"], 3)
        self.assertEqual(rows[11601]["achieve_time"], 77)
        self.assertEqual(rows[11601]["complete_flag"], 1)
        self.assertEqual(rows[11602]["progress"], 3)
        self.assertEqual(rows[11602]["achieve_time"], _NOW)
        self.assertEqual(rows[11603]["progress"], 3)
        self.assertEqual(rows[11701]["progress"], 2)
        self.assertEqual(rows[11701]["achieve_time"], _NOW)
        self.assertEqual(rows[11702]["progress"], 3)
        self.assertEqual(rows[11702]["achieve_time"], 91)

    def test_110_missing_clear_times_keeps_lower_bound_and_malformed_value_fails(self):
        own = {"hero_info_list": [
            {"unlock": 1, "hero_base_info": {"id": 1011}, "clear_times": 100},
            {"unlock": 1, "hero_base_info": {"id": 1012}},
        ]}
        values = _values(ready={11701: 2})
        advanced = achievement.advance_provider(values, own, _NOW)
        before_rows = {row["id"]: row for row in values[53001]["achievement_list"]}
        after_rows = {row["id"]: row for row in advanced["achievement_list"]}
        self.assertEqual(after_rows[11701], before_rows[11701])
        self.assertEqual(after_rows[11702], before_rows[11702])

        malformed = deepcopy(own)
        malformed["hero_info_list"][1]["clear_times"] = "100"
        with self.assertRaisesRegex(ValueError, "achievement-proficiency-value-invalid"):
            achievement.advance_provider(values, malformed, _NOW)

    def test_100004_does_not_infer_death_count_from_chapter_clear_times(self):
        values = _values(ready={50101: 0})
        own = {
            "hero_info_list": [],
            "user_chapter_list": [{"id": 1030007, "clear_times": 1}],
            "death_count": 0,
        }
        before = deepcopy(values[53001])
        self.assertEqual(achievement.advance_provider(values, own, _NOW), before)

    def test_105_106_reject_present_malformed_values_but_skip_missing_optional_rows(self):
        values = _values()
        self.assertEqual(achievement.advance_provider(values, _own_with_heroes([(999999, 1)]), _NOW),
                         values[53001])
        hero_id = next(iter(achievement.growth_rules.HERO_RULES))
        skill_id = achievement.growth_rules.HERO_RULES[hero_id]["skills"][0]
        duplicate = _owned_progress_hero(hero_id, skill=[
            {"skill_id": skill_id, "skill_level": 1},
            {"skill_id": skill_id, "skill_level": 2},
        ])
        with self.assertRaisesRegex(ValueError, "achievement-skill-duplicate-id"):
            achievement.advance_provider(values, {"hero_info_list": [duplicate]}, _NOW)
        malformed = _owned_progress_hero(hero_id, skill=[
            {"skill_id": skill_id, "skill_level": "bad"},
        ])
        with self.assertRaisesRegex(ValueError, "achievement-skill-level-invalid"):
            achievement.advance_provider(values, {"hero_info_list": [malformed]}, _NOW)
        bad_star = _owned_progress_hero(hero_id, star="600")
        with self.assertRaisesRegex(ValueError, "achievement-hero-star-invalid"):
            achievement.advance_provider(values, {"hero_info_list": [bad_star]}, _NOW)

    def test_observe_owned_detaches_provider_and_emits_protocol_only_progress_delta(self):
        values = _values()
        provider_before = deepcopy(values[53001])
        hero_id = next(
            hero_id for hero_id, config in achievement.growth_rules.HERO_RULES.items()
            if len(config["skills"]) >= 5
        )
        skill_ids = achievement.growth_rules.HERO_RULES[hero_id]["skills"][:5]
        own = {"hero_info_list": [_owned_progress_hero(
            hero_id, skill=[{"skill_id": skill_id, "skill_level": 5}
                            for skill_id in skill_ids],
        )]}
        projector = achievement.Projector(values)
        self.assertTrue(projector.observe_owned(own, _NOW))
        self.assertEqual(values[53001], provider_before)
        update = achievement.progress_notification(provider_before, projector._provider)
        self.assertEqual(update[0:2], (53003, "p53_pb.sc_53003"))
        rows = update[2]["achievement_progress"]
        race = achievement_rules.HERO_RACE.get(hero_id)
        expected = {
            achievement_id for achievement_id, rule in achievement_rules.ACHIEVEMENT_RULES.items()
            if ((rule["condition"] == 106 and rule["parameter"][0] == 0
                 and rule["parameter"][1] <= 25)
                or (rule["condition"] == 101 and rule["parameter"] == [race]))
        }
        self.assertEqual({row["id"] for row in rows}, expected)
        self.assertTrue(all(set(row) == {"id", "progress", "achieve_time", "complete_flag"}
                            for row in rows))
        self.assertEqual(achievement.progress_notification(projector._provider,
                                                           projector._provider), None)

    def test_four_ready_claims_batch_wallet_and_frame_rewards_once(self):
        ready = {10410: 3, 14508: 365, 14509: 666, 15303: 10}
        values = _values(ready=ready, frames=[{"id": 2026, "obtain_time": 4, "lasted_time": 0}])
        own = _own_with_heroes([])
        balances, sources = {1: 100, 33: 600}, {1: 15009, 33: 15009}
        projector = achievement.Projector(values)
        transaction = achievement.make_transaction(53004, {"id": [10410, 15303, 14508, 14509]}, _NOW)

        rewards = projector.apply(transaction, own, values, balances, sources)
        self.assertEqual(rewards, [
            {"id": 2723, "num": 1}, {"id": 2722, "num": 1},
            {"id": 33, "num": 10}, {"id": 1, "num": 40},
        ])
        self.assertEqual(balances, {1: 140, 33: 610})
        self.assertEqual(sources, {1: 15009, 33: 15009})
        self.assertEqual(projector._provider_updates[32009]["icon_frame_list"], [
            {"id": 2026, "obtain_time": 4, "lasted_time": 0},
            {"id": 2722, "obtain_time": _NOW, "lasted_time": 0},
            {"id": 2723, "obtain_time": _NOW, "lasted_time": 0},
        ])
        claimed = {row["id"]: row for row in projector._provider["achievement_list"]}
        self.assertTrue(all(claimed[achievement_id]["complete_flag"] == 1
                            for achievement_id in ready))

        current = deepcopy(values)
        projector.render_into(current)
        current[32009] = deepcopy(projector._provider_updates[32009])
        before_balances = deepcopy(balances)
        duplicate = achievement.make_transaction(53004, {"id": [10410, 14508]}, _NOW + 1)
        self.assertEqual(projector.apply(duplicate, own, current, balances, sources), [])
        self.assertEqual(balances, before_balances)
        self.assertEqual(projector._response, {"result": 0, "reward_list": []})
        self.assertEqual(projector._provider_updates, {})

    def test_all_new_permanent_asset_routes_grant_32009_ownership(self):
        for item_id, route in achievement_rules.ASSET_REWARD_ROUTES.items():
            with self.subTest(item_id=item_id):
                achievement_id = next(
                    achievement_id for achievement_id, rule in achievement_rules.ACHIEVEMENT_RULES.items()
                    if any(pair[0] == item_id for pair in rule["reward"])
                )
                rule = achievement_rules.ACHIEVEMENT_RULES[achievement_id]
                values = _values(ready={achievement_id: rule["need"]})
                own = _own_with_heroes([])
                balances, sources = {1: 100, 33: 600}, {1: 15009, 33: 15009}
                provider_before = deepcopy(values[32009])
                projector = achievement.Projector(values)
                projector.apply(
                    achievement.make_transaction(53004, {"id": [achievement_id]}, _NOW),
                    own, values, balances, sources,
                )
                provider = projector._provider_updates[32009]
                field = route["field"]
                changed_fields = {field}
                for reward_item, _amount in rule["reward"]:
                    if reward_item in achievement_rules.FRAME_REWARD_ITEMS:
                        changed_fields.add("icon_frame_list")
                    elif reward_item in achievement_rules.ASSET_REWARD_ROUTES:
                        changed_fields.add(
                            achievement_rules.ASSET_REWARD_ROUTES[reward_item]["field"]
                        )
                if route["wire"] == "uint32":
                    self.assertIn(item_id, provider[field])
                else:
                    self.assertIn({"id": item_id, "lasted_time": 0, "obtain_time": _NOW},
                                  provider[field])
                for key, value in provider_before.items():
                    if key not in changed_fields:
                        self.assertEqual(provider[key], value)

    def test_profile_asset_existing_permanent_is_stable_and_timed_becomes_permanent(self):
        achievement_id = 14512
        need = achievement_rules.ACHIEVEMENT_RULES[achievement_id]["need"]
        values = _values(ready={achievement_id: need}, frames=[
            {"id": 2726, "obtain_time": 5, "lasted_time": 0, "extra": "keep"},
        ])
        values[32009]["information_background_list"] = [
            {"id": 8019, "lasted_time": 0, "obtain_time": 9, "extra": "keep"},
        ]
        before = deepcopy(values[32009])
        projector = achievement.Projector(values)
        projector.apply(achievement.make_transaction(53004, {"id": [achievement_id]}, _NOW),
                        _own_with_heroes([]), values, {1: 100, 33: 600},
                        {1: 15009, 33: 15009})
        self.assertEqual(projector._provider_updates, {})
        self.assertEqual(values[32009], before)

        values[32009]["icon_frame_list"][0]["lasted_time"] = 25
        values[32009]["information_background_list"][0]["lasted_time"] = 25
        provider, gained = achievement._grant_profile_assets(values, {2726, 8019}, _NOW)
        self.assertEqual(gained, {2726, 8019})
        self.assertEqual(provider["icon_frame_list"], [
            {"id": 2726, "obtain_time": _NOW, "lasted_time": 0, "extra": "keep"},
        ])
        self.assertEqual(provider["information_background_list"], [
            {"id": 8019, "lasted_time": 0, "obtain_time": _NOW, "extra": "keep"},
        ])

    def test_malformed_profile_asset_lists_records_and_duplicates_reject_atomically(self):
        values = _values(ready={11704: achievement_rules.ACHIEVEMENT_RULES[11704]["need"]})
        own, balances, sources = _own_with_heroes([]), {1: 100, 33: 600}, {1: 15009, 33: 15009}
        values[32009]["all_sticker_list"] = [3002, 3002]
        projector = achievement.Projector(values)
        before = deepcopy(projector._provider)
        with self.assertRaisesRegex(ValueError, "achievement-profile-asset-duplicate-id"):
            projector.apply(achievement.make_transaction(53004, {"id": [11704]}, _NOW),
                            own, values, balances, sources)
        self.assertEqual(projector._provider, before)
        self.assertEqual(balances, {1: 100, 33: 600})

        values[32009]["all_sticker_list"] = "bad"
        with self.assertRaisesRegex(ValueError, "achievement-profile-asset-list-invalid"):
            achievement._grant_profile_assets(values, {3002}, _NOW)
        values[32009]["tag_info_list"] = [{"id": 7026, "lasted_time": 0}]
        with self.assertRaisesRegex(ValueError, "achievement-profile-asset-row-invalid"):
            achievement._grant_profile_assets(values, {7026}, _NOW)

    def test_unsupported_mixed_batch_and_wallet_overflow_are_atomic(self):
        unsupported_id = 10410
        unsupported_need = achievement_rules.ACHIEVEMENT_RULES[unsupported_id]["need"]
        values = _values(ready={unsupported_id: unsupported_need})
        own = _own_with_heroes([])
        projector = achievement.Projector(values)
        original = deepcopy(projector._provider)
        balances, sources = {1: 10, 33: 0}, {1: 15009, 33: 15009}
        rule = deepcopy(achievement_rules.ACHIEVEMENT_RULES[unsupported_id])
        rule["reward"] = [[1, 10], [33, 5], [999999, 1]]
        transaction = achievement.make_transaction(53004, {"id": [unsupported_id]}, _NOW)
        with patch.dict(achievement_rules.ACHIEVEMENT_RULES, {unsupported_id: rule}):
            with self.assertRaises(ValueError):
                projector.apply(transaction, own, values, balances, sources)
        self.assertEqual(projector._provider, original)
        self.assertEqual(balances, {1: 10, 33: 0})

        overflow_values = _values(ready={10410: 3})
        overflow_projector = achievement.Projector(overflow_values)
        overflow_balances = {1: 0xFFFFFFF0, 33: 0}
        overflow_sources = {1: 15009, 33: 15009}
        overflow_before = deepcopy(overflow_projector._provider)
        with self.assertRaises(ValueError):
            overflow_projector.apply(
                achievement.make_transaction(53004, {"id": [10410]}, _NOW),
                own, overflow_values, overflow_balances, overflow_sources,
            )
        self.assertEqual(overflow_projector._provider, overflow_before)
        self.assertEqual(overflow_balances, {1: 0xFFFFFFF0, 33: 0})

    def test_story_line_means_read_ids_and_new_reads_require_unlock_points(self):
        already_read = _values(story_line=[1, 2, 3, 4, 5, 6])
        projector = achievement.Projector(already_read)
        read = achievement.make_transaction(53006, {"id": 3}, _NOW)
        trial, _own, costs, refunds = projector.preview(read, _own_with_heroes([]), already_read)
        self.assertEqual((costs, refunds), ({}, {}))
        self.assertEqual(trial._provider["story_line"], [1, 2, 3, 4, 5, 6])

        locked = _values(story_line=[], ready={})
        locked[15009]["currency_list"][1]["num"] = 199
        locked_projector = achievement.Projector(locked)
        with self.assertRaises(ValueError):
            locked_projector.preview(
                achievement.make_transaction(53006, {"id": 2}, _NOW),
                _own_with_heroes([]), locked,
            )
        locked[15009]["currency_list"][1]["num"] = 200
        unlocked_projector = achievement.Projector(locked)
        trial, _own, costs, refunds = unlocked_projector.preview(
            achievement.make_transaction(53006, {"id": 2}, _NOW),
            _own_with_heroes([]), locked,
        )
        self.assertEqual(trial._provider["story_line"], [2])
        self.assertEqual((costs, refunds), ({}, {}))

        balance_values = _values(story_line=[])
        balance_values[15009]["currency_list"][1]["num"] = 0
        balance_projector = achievement.Projector(balance_values)
        balances, sources = {1: 100, 33: 200}, {1: 15009, 33: 15009}
        balance_projector.apply(
            achievement.make_transaction(53006, {"id": 2}, _NOW),
            _own_with_heroes([]), balance_values, balances, sources,
        )
        self.assertEqual(balance_projector._provider["story_line"], [2])

    def test_profile_selection_and_secondary_frame_provider_survive_cold_replay(self):
        values = _values(
            ready={14508: 365, 14509: 666},
            frames=[{"id": 2026, "obtain_time": 2, "lasted_time": 0}],
        )
        own = _own_with_heroes([])
        base_balances, base_sources = {1: 100, 33: 600}, {1: 15009, 33: 15009}
        transactions = [
            h08_profile.make_transaction(32034, {"iconframe_id": 2026}, _NOW + 1),
            achievement.make_transaction(53004, {"id": [14508]}, _NOW + 2),
            h08_profile.make_transaction(32034, {"iconframe_id": 2722}, _NOW + 3),
            achievement.make_transaction(53004, {"id": [14509]}, _NOW + 4),
        ]
        self.assertTrue(all(transaction is not None for transaction in transactions))
        settings = {"revision": 4, "role_transactions": transactions}
        with patch.object(gear, "modules", return_value=_rule_modules()):
            overlays_one = {}
            first = role_transactions.project_role_transactions(
                values, settings, _NOW + 10, base_balances, base_sources,
                provider_overlays=overlays_one,
                provider_commands={53001, 32009},
            )
            overlays_cold = {}
            cold = role_transactions.project_role_transactions(
                values, settings, _NOW + 10, base_balances, base_sources,
                provider_overlays=overlays_cold,
                provider_commands={53001, 32009},
            )
        own_after, balances_after, sources_after, _rewards = first
        cold_own, cold_balances, cold_sources, _cold_rewards = cold
        self.assertEqual(own_after, cold_own)
        self.assertEqual(balances_after, cold_balances)
        self.assertEqual(sources_after, cold_sources)
        self.assertEqual(overlays_one, overlays_cold)
        frame_provider = overlays_one[32009]
        self.assertEqual(frame_provider["icon_frame"], 2722)
        self.assertEqual({row["id"] for row in frame_provider["icon_frame_list"]},
                         {2026, 2722, 2723})
        self.assertEqual({row["id"] for row in overlays_one[53001]["achievement_list"]
                          if row["complete_flag"] == 1}, {14508, 14509})

    def test_owned_star_and_skill_projection_uses_seed_time_across_cold_and_checkpoint_replay(self):
        from v5_server.business.h07_gear_rpc import ReplayCheckpoint

        seed_timestamp = _NOW - 100
        hero_id = next(
            hero_id for hero_id, config in achievement.growth_rules.HERO_RULES.items()
            if len(config["skills"]) >= 5
        )
        skill_ids = achievement.growth_rules.HERO_RULES[hero_id]["skills"][:5]
        own = {"hero_info_list": [_owned_progress_hero(
            hero_id, star=300,
            skill=[{"skill_id": skill_id, "skill_level": 5} for skill_id in skill_ids],
        )]}
        values = _values()
        values[14009] = deepcopy(own)
        values[10503] = {"timestamp": seed_timestamp}
        settings = {"role_transactions": []}
        balances, sources = {1: 100, 33: 600}, {1: 15009, 33: 15009}

        overlays_cold = {}
        cold = role_transactions.project_role_transactions(
            values, settings, _NOW, balances, sources,
            provider_overlays=overlays_cold, provider_commands={53001},
        )
        checkpoint = ReplayCheckpoint()
        overlays_first = {}
        first = role_transactions.project_role_transactions(
            values, settings, _NOW, balances, sources,
            provider_overlays=overlays_first, provider_commands={53001}, checkpoint=checkpoint,
        )
        overlays_restored = {}
        restored = role_transactions.project_role_transactions(
            values, settings, _NOW, balances, sources,
            provider_overlays=overlays_restored, provider_commands={53001}, checkpoint=checkpoint,
        )

        self.assertEqual(first, cold)
        self.assertEqual(restored, cold)
        self.assertEqual(overlays_first, overlays_cold)
        self.assertEqual(overlays_restored, overlays_cold)
        rows = {row["id"]: row for row in overlays_cold[53001]["achievement_list"]}
        self.assertEqual((rows[10501]["progress"], rows[10501]["achieve_time"]),
                         (1, seed_timestamp))
        self.assertEqual((rows[10901]["progress"], rows[10901]["achieve_time"]),
                         (1, seed_timestamp))
        self.assertEqual(values[53001]["achievement_list"], _hall_provider()["achievement_list"])


class AchievementHandlerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _plan(self, path, values):
        from v5_server.business.h07_gear_rpc import ReplayCheckpoint

        class Plan:
            pass

        plan = Plan()
        plan._codec = self.codec
        plan._content = {"starter": {"skin_id": 1}}
        plan._now = lambda: _NOW
        plan._now_value = _NOW
        plan._role_transactions_enabled = True
        plan._seed = {"records": [
            {"command": command, "values": deepcopy(value)}
            for command, value in values.items()
        ]}
        plan._base_balances = {
            row["id"]: row["num"]
            for command, field in ((15009, "currency_list"), (17009, "material_list"))
            for row in values[command][field]
        }
        plan._base_sources = {
            row["id"]: command
            for command, field in ((15009, "currency_list"), (17009, "material_list"))
            for row in values[command][field]
        }
        allowed = deepcopy(role_transactions.allowed_role_targets(values[14009]))
        allowed.update(gear.allowed_targets(values))
        plan._settings_store = settings_store.SettingsStore(
            path,
            binding={"session_config_sha256": "1" * 64, "seed_sha256": "2" * 64,
                     "content_config_sha256": "3" * 64},
            allowed_skins={}, allowed_scenes=set(), allowed_bgm=set(),
            enable_daily_sign=True, allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True, allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(), enable_role_transactions=True,
            allowed_role_targets=allowed, allowed_role_item_ids={1, 33},
        )
        plan._role_replay_checkpoint = ReplayCheckpoint()

        def snapshot_values(settings, supplied=None):
            return ({row["command"]: row["values"] for row in plan._seed["records"]}
                    if supplied is None else supplied)

        def daily_sign_snapshot(now, settings, *, include_role_transactions=True):
            return None, [], dict(plan._base_balances), dict(plan._base_sources)

        def role_projection(now, settings, balances, sources, *, values=None,
                            provider_overlays=None, provider_commands=None):
            return role_transactions.project_role_transactions(
                snapshot_values(settings, values), settings, now, balances, sources,
                provider_overlays=provider_overlays, provider_commands=provider_commands,
                checkpoint=plan._role_replay_checkpoint,
            )

        def save_setting(kind, *arguments):
            if kind != "role_transaction":
                raise AssertionError(f"unexpected save kind {kind}")
            transaction, revision = arguments
            try:
                plan._settings_store.commit_role_transaction(
                    transaction, expected_revision=revision,
                )
            except settings_store.SettingsStoreError as error:
                raise InitializationError(error.code) from None

        plan._daily_sign_snapshot = daily_sign_snapshot
        plan._role_projection = role_projection
        plan._save_setting = save_setting
        return plan

    def test_business_rejection_keeps_connection_open_then_claim_succeeds(self):
        values = _values(ready={10410: 3})
        # Use the full local role fixture required by archive normalization.
        fixture_values = role_fixtures._values()
        values[14009] = fixture_values[14009]
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        with patch.object(gear, "modules", return_value=_rule_modules()):
            plan = self._plan(Path(temp.name) / "settings.json", values)
        self.addCleanup(plan._settings_store.close)
        class BaseConnection:
            state = "authenticated"
            events = ()
        connection = OwnAccountConnection(plan, BaseConnection(), "game")
        connection._state = "initialized"

        with patch.object(gear, "modules", return_value=_rule_modules()):
            invalid = ClientFrame(
                53004, 1, 0,
                self.codec.encode("p53_pb.cs_53004", {"id": [10410, 999999]}), 8,
            )
            before = plan._settings_store.snapshot()
            refused = achievement.handle_achievement_rpc(connection, invalid)
            self.assertEqual([frame.command for frame in refused], [53005])
            self.assertEqual(self.codec.decode("p53_pb.sc_53005", refused[-1].body),
                             {"result": 2})
            self.assertEqual(connection._state, "initialized")
            self.assertEqual(plan._settings_store.snapshot(), before)

            accepted = ClientFrame(
                53004, 2, refused[-1].server_index,
                self.codec.encode("p53_pb.cs_53004", {"id": [10410]}), 8,
            )
            replies = achievement.handle_achievement_rpc(connection, accepted)
            self.assertEqual(self.codec.decode("p53_pb.sc_53005", replies[-1].body).get("result"), 0)
            self.assertEqual([frame.command for frame in replies], [17023, 53005])
            self.assertEqual(self.codec.decode("p53_pb.sc_53005", replies[-1].body), {
                "result": 0,
                "reward_list": [{"id": 33, "num": 5}, {"id": 1, "num": 20}],
            })
            self.assertEqual(self.codec.decode("p17_pb.sc_17023", replies[0].body), {
                "normal_items": [{"id": 1, "num": 120}, {"id": 33, "num": 605}],
            })
            self.assertEqual(connection._state, "initialized")
            self.assertEqual(plan._settings_store.snapshot()["revision"], before["revision"] + 1)

            duplicate = ClientFrame(
                53004, 3, replies[-1].server_index,
                self.codec.encode("p53_pb.cs_53004", {"id": [10410]}), 8,
            )
            duplicate_replies = achievement.handle_achievement_rpc(connection, duplicate)
            self.assertEqual([frame.command for frame in duplicate_replies], [53005])
            self.assertEqual(self.codec.decode("p53_pb.sc_53005", duplicate_replies[-1].body),
                             {"result": 0})
            self.assertEqual(plan._settings_store.snapshot()["revision"], before["revision"] + 1)

            read = ClientFrame(
                53006, 4, duplicate_replies[-1].server_index,
                self.codec.encode("p53_pb.cs_53006", {"id": 3}), 8,
            )
            read_replies = achievement.handle_achievement_rpc(connection, read)
            self.assertEqual([frame.command for frame in read_replies], [53007])
            self.assertEqual(self.codec.decode("p53_pb.sc_53007", read_replies[-1].body),
                             {"result": 0})
            self.assertEqual(plan._settings_store.snapshot()["revision"], before["revision"] + 1)
            self.assertEqual(connection._state, "initialized")


if __name__ == "__main__":
    unittest.main()
