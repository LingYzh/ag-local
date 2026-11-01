from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import test_h07_character_growth as growth_fixtures
import test_h07_equipment_enchant as enchant_fixtures
import test_h07_role_transactions_rpc as role_fixtures
import test_h07_station as station_fixtures
from v5_server.business import h07_equipment as equipment
from v5_server.business import h07_equipment_enchant as enchant
from v5_server.business import h07_role_stories as story_rules
from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business import h07_task_rewards as task_rules
from v5_server.business.h07_gear_rpc import ReplayCheckpoint


def _wallet(values: dict) -> tuple[dict[int, int], dict[int, int]]:
    balances: dict[int, int] = {}
    sources: dict[int, int] = {}
    for command, field in ((15009, "currency_list"), (17009, "material_list")):
        for row in values[command][field]:
            balances[row["id"]] = row["num"]
            sources[row["id"]] = command
    return balances, sources


def _gear_transaction(command: int, request: dict, timestamp: int) -> dict:
    module = equipment if command == 13016 else enchant
    transaction = module.make_transaction(command, request, timestamp)
    if transaction is None:
        raise AssertionError(f"fixture rejected gear request {command}: {request}")
    if "rng_seed" in transaction:
        transaction["rng_seed"] = "0123456789abcdef0123456789abcdef"
    return transaction


def _combined_fixture() -> tuple[dict, dict, dict[int, int], dict[int, int], int]:
    timestamp = station_fixtures._epoch(day=27, hour=4, minute=30, month=10)
    values, _old_own, _old_balances, _old_sources = enchant_fixtures._fixture()

    own = role_fixtures._values()[14009]
    hero = growth_fixtures._hero(
        hero_id=role_fixtures._HERO_ID,
        level=1,
        skill_id=role_fixtures._HERO_ID * 1000 + 101,
        exp=0,
    )
    hero["trust"] = {"level": 1, "exp": 0, "mood": 3, "relation": {}}
    hero["equip"] = [{"pos": 1, "equip_id": 9001}]
    own["hero_info_list"] = [hero]
    values[14009] = own
    values[12009] = {"user_level": 100}

    station_values = station_fixtures._values(
        anchor=timestamp - 20_000,
        queue=[station_fixtures._queue(
            10001, 10001, 4, start=timestamp - 15_000,
        )],
    )
    values[10503] = station_values[10503]
    values[67001] = station_values[67001]

    currency_rows = {
        row["id"]: deepcopy(row)
        for row in station_values[15009]["currency_list"]
    }
    currency_rows[1] = {"id": 1, "num": 0, "time_valid": 0}
    currency_rows[2] = {"id": 2, "num": 1_000_000, "time_valid": 0}
    values[15009] = {
        "currency_list": [currency_rows[item_id] for item_id in sorted(currency_rows)],
    }
    material_ids = (
        40101, 40102, 40103, 40104, 40201, 40202, 40203,
        40501, 40502, 40503, 40504,
        40601, 40602, 40603, 40604, 40701, 40801, 40802, 40803,
        41201, 50048,
    )
    values[17009] = {
        "material_list": [{"id": item_id, "num": 1000} for item_id in material_ids],
    }
    values[28001] = {"assignment_list": [{
        "id": 202501, "progress": 1, "complete_flag": 0, "expired_timestamp": 0,
    }]}
    balances, sources = _wallet(values)
    return values, own, balances, sources, timestamp


def _combined_ledger(timestamp: int) -> list[dict]:
    return [
        role_fixtures._gift("trust_gift", 50048, 1, timestamp),
        {
            "kind": "hero_exp",
            "target_id": role_fixtures._HERO_ID,
            "items": [{"id": 40104, "num": 1}],
            "timestamp": timestamp + 1,
        },
        _gear_transaction(13028, {
            "equip_id": 7001, "enchant_slot_id": 1, "pool_id": 1, "lock_type": 0,
        }, timestamp + 2),
        _gear_transaction(13016, {"equip_id": 7001, "is_lock": False}, timestamp + 3),
        _gear_transaction(13030, {
            "equip_id": 7001, "enchant_slot_id": 1,
            "confirm": True, "preview_index": 1,
        }, timestamp + 4),
        station_fixtures._transaction(
            67006, {"area_id": 10001}, timestamp + 5,
            seed="fedcba9876543210fedcba9876543210",
        ),
        {
            "kind": "task_reward",
            "target_id": 202501,
            "items": [],
            "timestamp": timestamp + 6,
        },
    ]


def _context(values, settings, balances, sources, navigation_catalog=None):
    return {
        "values": values,
        "settings": {
            key: value for key, value in settings.items()
            if key not in ("role_transactions", "revision")
        },
        "balances": dict(balances),
        "sources": dict(sources),
        "catalog": id(navigation_catalog),
        "rules": role_transactions.RULES_SHA256,
    }


class _CountingCheckpoint(ReplayCheckpoint):
    def __init__(self):
        super().__init__()
        self.restore_offsets = []

    def restore(self, context, ledger, now, *args, **kwargs):
        restored = super().restore(context, ledger, now, *args, **kwargs)
        self.restore_offsets.append(None if restored is None else restored[1])
        return restored


def _project(values, settings, now, balances, sources, checkpoint=None,
             navigation_catalog=None):
    overlays = {}
    result = role_transactions.project_role_transactions(
        values,
        settings,
        now,
        balances,
        sources,
        navigation_catalog=navigation_catalog,
        provider_overlays=overlays,
        checkpoint=checkpoint,
    )
    return result, overlays


def _assert_cached_matches_cold(test_case, values, settings, now, balances, sources, checkpoint):
    cached = _project(values, settings, now, balances, sources, checkpoint)
    cold = _project(values, settings, now, balances, sources)
    test_case.assertEqual(cached, cold)
    return cached


class RoleReplayCheckpointTests(unittest.TestCase):
    def test_mail_ui_metadata_and_summary_overlay_reuse_role_checkpoint(self):
        values, _own, balances, sources, timestamp = _combined_fixture()
        values[30001] = {"unread_number": 2}
        ledger = _combined_ledger(timestamp)
        settings = {
            "revision": 4,
            "role_transactions": ledger,
            "mail_reads": [101],
            "mail_collection": {},
            "story_completions": [],
        }
        catalog = object()
        checkpoint = _CountingCheckpoint()
        initial, _ = _project(
            values, settings, timestamp + 120, balances, sources,
            checkpoint, navigation_catalog=catalog,
        )

        changed_values = deepcopy(values)
        changed_values[30001]["unread_number"] = 7
        changed_settings = deepcopy(settings)
        changed_settings["mail_reads"].append(102)
        changed_settings["mail_collection"] = {
            "103": {"collected": True, "collect_date": timestamp + 10},
        }
        cached = _project(
            changed_values, changed_settings, timestamp + 120, balances, sources,
            checkpoint, navigation_catalog=catalog,
        )
        cold = _project(
            changed_values, changed_settings, timestamp + 120, balances, sources,
            navigation_catalog=catalog,
        )

        self.assertEqual(cached, cold)
        self.assertEqual(checkpoint.restore_offsets, [None, len(ledger)])
        self.assertEqual(cached[0], initial)

    def test_catalog_identity_still_invalidates_role_checkpoint(self):
        values, _own, balances, sources, timestamp = _combined_fixture()
        settings = {"revision": 1, "role_transactions": _combined_ledger(timestamp)}
        checkpoint = _CountingCheckpoint()
        first_catalog = object()
        next_catalog = object()

        _project(values, settings, timestamp + 120, balances, sources, checkpoint,
                 navigation_catalog=first_catalog)
        _project(values, settings, timestamp + 120, balances, sources, checkpoint,
                 navigation_catalog=next_catalog)

        self.assertEqual(checkpoint.restore_offsets, [None, None])

    def test_append_uncommitted_candidate_rollback_and_same_revision_ledger_change(self):
        values, _own, balances, sources, timestamp = _combined_fixture()
        ledger = _combined_ledger(timestamp)
        settings = {"revision": 17, "role_transactions": deepcopy(ledger)}
        now = timestamp + 120
        original_inputs = deepcopy((values, settings, balances, sources))
        checkpoint = ReplayCheckpoint()

        persisted, _overlays = _assert_cached_matches_cold(
            self, values, settings, now, balances, sources, checkpoint,
        )
        self.assertEqual(persisted[3][-1], [
            {"id": 1, "num": 150},
            {"id": 40103, "num": 20},
            {"id": 2, "num": 30000},
        ])
        self.assertEqual(
            task_rules.project_task_state(values, settings, now).tasks[202501]["complete_flag"],
            1,
        )
        cached_prefix = checkpoint.restore(
            _context(values, settings, balances, sources), ledger, now,
        )
        self.assertIsNotNone(cached_prefix)
        self.assertEqual(cached_prefix[1], len(ledger))

        # Model an RPC candidate evaluated before durable commit. It deliberately
        # keeps the same revision number and must not become the persisted ledger.
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(role_fixtures._gift(
            "trust_gift", 50048, 3, timestamp + 6,
        ))
        candidate["role_transactions"].append(_gear_transaction(
            13016, {"equip_id": 7001, "is_lock": True}, timestamp + 7,
        ))
        candidate["role_transactions"].append({
            "kind": "weapon_exp",
            "target_id": role_fixtures._HERO_ID,
            "items": [
                {"id": 40201, "num": 1},
                {"id": 40202, "num": 1},
                {"id": 40203, "num": 5},
            ],
            "timestamp": timestamp + 8,
        })
        candidate_hit = checkpoint.restore(
            _context(values, candidate, balances, sources),
            candidate["role_transactions"],
            now,
        )
        self.assertIsNotNone(candidate_hit)
        self.assertEqual(candidate_hit[1], len(ledger))
        candidate_result, candidate_overlays = _assert_cached_matches_cold(
            self, values, candidate, now, balances, sources, checkpoint,
        )
        self.assertNotEqual(candidate_result[0], persisted[0])
        self.assertNotEqual(candidate_result[1], persisted[1])
        self.assertTrue(candidate_overlays[13009]["equip_list"][0]["is_lock"])
        self.assertEqual((values, settings, balances, sources), original_inputs)

        # Returning to the durable shorter prefix after an uncommitted
        # candidate must select the still-retained committed branch.
        durable_hit = checkpoint.restore(
            _context(values, settings, balances, sources), ledger, now,
        )
        self.assertIsNotNone(durable_hit)
        self.assertEqual(durable_hit[1], len(ledger))
        rolled_back = _assert_cached_matches_cold(
            self, values, settings, now, balances, sources, checkpoint,
        )
        self.assertEqual(rolled_back[0], persisted)
        self.assertEqual(rolled_back[1], _overlays)
        self.assertTrue(candidate_overlays)

        # A same-revision edit to a ledger row is a divergent prefix, not a cache hit.
        changed = deepcopy(settings)
        changed["role_transactions"][0]["items"][0]["num"] = 2
        self.assertEqual(changed["revision"], settings["revision"])
        self.assertIsNone(checkpoint.restore(
            _context(values, changed, balances, sources),
            changed["role_transactions"],
            now,
        ))
        changed_result, _changed_overlays = _assert_cached_matches_cold(
            self, values, changed, now, balances, sources, checkpoint,
        )
        self.assertNotEqual(changed_result[0], persisted)

    def test_wallet_and_values_changes_miss_and_match_fresh_projection(self):
        values, _own, balances, sources, timestamp = _combined_fixture()
        settings = {"revision": 4, "role_transactions": _combined_ledger(timestamp)}
        now = timestamp + 120
        checkpoint = ReplayCheckpoint()
        baseline, _overlays = _assert_cached_matches_cold(
            self, values, settings, now, balances, sources, checkpoint,
        )

        changed_wallet = dict(balances)
        changed_wallet[50048] += 9
        self.assertIsNone(checkpoint.restore(
            _context(values, settings, changed_wallet, sources),
            settings["role_transactions"],
            now,
        ))
        wallet_result, _wallet_overlays = _assert_cached_matches_cold(
            self, values, settings, now, changed_wallet, sources, checkpoint,
        )
        self.assertEqual(wallet_result[1][50048], baseline[1][50048] + 9)

        changed_values = deepcopy(values)
        changed_values[14009]["hero_info_list"][0]["trust"]["exp"] += 73
        changed_values[13009]["equip_list"][0]["hero_id"] = role_fixtures._HERO_ID
        self.assertIsNone(checkpoint.restore(
            _context(changed_values, settings, balances, sources),
            settings["role_transactions"],
            now,
        ))
        changed_result, overlays = _assert_cached_matches_cold(
            self, changed_values, settings, now, balances, sources, checkpoint,
        )
        self.assertEqual(
            changed_result[0]["hero_info_list"][0]["trust"]["exp"],
            baseline[0]["hero_info_list"][0]["trust"]["exp"] + 73,
        )
        self.assertEqual(overlays[13009]["equip_list"][0]["hero_id"],
                         role_fixtures._HERO_ID)

    def test_settings_change_replays_story_gate_instead_of_using_cached_success(self):
        story_id = next(iter(story_rules.SUPER_STORY_PICTURES))
        archive_id, slot, _pictures = story_rules.SUPER_STORY_PICTURES[story_id]
        hero_id = archive_id
        hero = growth_fixtures._hero(
            hero_id=hero_id,
            level=20,
            skill_id=hero_id * 1000 + 101,
        )
        hero["trust"] = {"level": 5, "exp": 0, "mood": 3, "relation": {}}
        normal_story_ids = [
            candidate for candidate, rule in story_rules.STORY_RULES.items()
            if rule[0] == archive_id
        ]
        values = {14009: {
            "hero_info_list": [hero],
            "archives": [{
                "archive_id": archive_id,
                "exp": 1000,
                "video_list": normal_story_ids,
                "super_heart_link_list": [{"index": slot, "is_viewed": False}],
            }],
        }}
        transaction = {
            "kind": "super_story_read",
            "target_id": story_id,
            "items": [],
            "timestamp": 100,
        }
        settings = {
            "revision": 9,
            "story_completions": [story_id],
            "role_transactions": [transaction],
        }
        checkpoint = ReplayCheckpoint()
        completed, _overlays = _assert_cached_matches_cold(
            self, values, settings, 200, {}, {}, checkpoint,
        )
        archive = next(row for row in completed[0]["archives"]
                       if row["archive_id"] == archive_id)
        self.assertTrue(next(row for row in archive["super_heart_link_list"]
                             if row["index"] == slot)["is_viewed"])

        changed_settings = deepcopy(settings)
        changed_settings["story_completions"] = []
        self.assertIsNone(checkpoint.restore(
            _context(values, changed_settings, {}, {}),
            changed_settings["role_transactions"],
            200,
        ))
        with self.assertRaisesRegex(ValueError, "role-super-story-not-completed"):
            _project(values, changed_settings, 200, {}, {}, checkpoint)
        with self.assertRaisesRegex(ValueError, "role-super-story-not-completed"):
            _project(values, changed_settings, 200, {}, {})

    def test_station_projection_matches_cold_across_daily_weekly_boundaries_and_clock_backstep(self):
        transaction_time = station_fixtures._epoch(
            day=27, hour=4, minute=30, month=10,
        )
        values = station_fixtures._values(
            anchor=transaction_time - 20_000,
            queue=[station_fixtures._queue(
                10001, 10001, 4, start=transaction_time - 15_000,
            )],
        )
        balances, sources = station_fixtures._balances(values)
        settings = {
            "revision": 1,
            "role_transactions": [station_fixtures._transaction(
                67006,
                {"area_id": 10001},
                transaction_time,
                seed="fedcba9876543210fedcba9876543210",
            )],
        }
        day_boundary = transaction_time + 3600
        week_boundary = transaction_time + 6 * 86400 + 3600
        checkpoint = ReplayCheckpoint()
        observed = {}
        for label, now in (
            ("transaction-day", transaction_time),
            ("next-day-same-week", day_boundary),
            ("next-week", week_boundary),
            ("clock-backstep", day_boundary),
        ):
            with self.subTest(clock=label):
                result, overlays = _assert_cached_matches_cold(
                    self, values, settings, now, balances, sources, checkpoint,
                )
                station = overlays[67001]
                observed[label] = (station["daily_time"], station["weekly_time"])
                self.assertGreater(result[1][56], balances[56])

        self.assertEqual(observed["transaction-day"], (1, 1))
        self.assertEqual(observed["next-day-same-week"], (0, 1))
        self.assertEqual(observed["next-week"], (0, 0))
        self.assertEqual(observed["clock-backstep"], (0, 1))

    def test_returned_own_wallet_rewards_and_overlays_do_not_alias_cached_state(self):
        values, _own, balances, sources, timestamp = _combined_fixture()
        settings = {"revision": 12, "role_transactions": _combined_ledger(timestamp)}
        now = timestamp + 120
        original_inputs = deepcopy((values, settings, balances, sources))
        checkpoint = ReplayCheckpoint()
        first, overlays = _project(values, settings, now, balances, sources, checkpoint)
        cold = _project(values, settings, now, balances, sources)
        self.assertEqual((first, overlays), cold)
        self.assertEqual((values, settings, balances, sources), original_inputs)

        first[0]["hero_info_list"][0]["trust"]["exp"] += 9999
        first[1][2] = 0
        first[2][50048] = 15009
        first[3][0].append({"caller_mutation": True})
        overlays[13009]["equip_list"][0]["enchant_slot_list"].clear()
        overlays[67001]["daily_time"] = 999

        restored, restored_overlays = _assert_cached_matches_cold(
            self, values, settings, now, balances, sources, checkpoint,
        )
        self.assertNotEqual(restored[0]["hero_info_list"][0]["trust"]["exp"],
                            first[0]["hero_info_list"][0]["trust"]["exp"])
        self.assertTrue(restored_overlays[13009]["equip_list"][0]["enchant_slot_list"])
        self.assertEqual(restored_overlays[67001]["daily_time"], 1)


if __name__ == "__main__":
    unittest.main()
