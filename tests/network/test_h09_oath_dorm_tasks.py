"""Client-backed dorm and assistant oath-task recovery tests."""
from copy import deepcopy
import hashlib
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h08_dorm_preferences as dorm
from v5_server.business import h08_oath_story_reads as oath
from v5_server.business import h08_oath_story_read_rules as rules
from v5_server.business.h07_gear_rpc import projector_key
from v5_server.business.h07_role_transactions import project_role_transactions
from v5_server.business.h09_runtime_state import SQLiteRuntimeState


_NOW = 1_800_000_000
_ASSIGNMENT_ASSET = ROOT / "qa" / "h08-evidence-implementation-20261027" / "progression-remaining" / "assets-04" / "WeddingAssignmentCfg.lua.bytes"


def _hero_oath(hero_id, level):
    row = oath._blank_hero(hero_id)
    row.update(oath=True, oath_level=level, oath_time=1)
    return row


def _assignment_rows(hero_id, level, progress=None):
    progress = progress or {}
    return [
        {"id": ident, "progress": progress.get(ident, 0),
         "complete_flag": 0, "expired_timestamp": 0}
        for ident, rule in rules.OATH_TASKS.items()
        if rule["hero_id"] == hero_id and rule["level"] == level
    ]


def _values(hero_id=1049, level=2, *, room_id=6, progress=None):
    archive_id = oath._archive_for_hero(hero_id)
    room = {"id": room_id, "pos_id": 103, "archives_id": [archive_id],
            "exp": 0, "liked_num": 0, "give_furnitures": []}
    return {
        14009: {"hero_info_list": [{
            "hero_base_info": {"id": hero_id}, "unlock": 1,
            "trust": {"level": 5, "exp": 0}, "clear_times": 0,
        }], "archives": [{"archive_id": archive_id, "video_list": []}]},
        14501: {"hero_oath": [_hero_oath(hero_id, level)]},
        14503: {"assignment_list": _assignment_rows(hero_id, level, progress), "send_type": 0},
        24009: {"user_chapter_list": []},
        32009: {"icon_frame_list": [], "tag_info_list": [], "chat_bubble_list": []},
        58001: {
            "backhome_hero": [], "canteens": [], "dorm": [deepcopy(room)],
            "furnitures": [{"furniture_id": 951001, "num": 1, "give_num": 0}],
        },
        58003: {"dorms": [dict(deepcopy(room), layout={"temp_id": 0, "furniture_pos_list": []})]},
    }


def _apply_login_observation(values, day, previous_day):
    key = projector_key(oath)
    projector = oath.Projector(values)
    runtime = SQLiteRuntimeState.__new__(SQLiteRuntimeState)
    runtime.plan = SimpleNamespace(
        _seed={"records": []},
        _role_replay_values=lambda _settings, _now: deepcopy(values),
    )
    runtime.fields = {"story_completions": []}
    runtime.role_state = {"own": deepcopy(values[14009]), "gear_projectors": {key: projector}}
    runtime.actual_login_state = {"last_observed_day": previous_day}
    runtime._actual_login_candidate = {"last_observed_day": day}
    runtime._own_with_fields = lambda own, _settings: own
    runtime._reencode_roots = lambda prepared, role, _task, **_kwargs: prepared.update(role=role)
    settings = {
        "poster": 1049,
        "story_completions": [],
        "role_transactions": SimpleNamespace(pending=[]),
    }
    prepared = {"role": runtime.role_state, "task": {}}
    runtime.prepare_login(settings, _NOW, prepared=prepared)
    current = prepared["role"]["gear_projectors"][key]
    assignments = current._provider_updates.get(14503, deepcopy(values.get(14503)))
    return prepared, assignments


def _replay_role_events(values, transactions):
    overlays = {}
    own, _balances, _sources, _rewards = project_role_transactions(
        values, {"role_transactions": transactions}, _NOW + 100,
        {951001: 1}, {951001: 58001},
        provider_overlays=overlays,
        provider_commands={14501, 14503, 24009, 32009, 58001, 58003},
    )
    projected = deepcopy(values)
    projected.update(overlays)
    projected[14009] = own
    return projected


class OathDormTaskTests(unittest.TestCase):
    def test_client_assignment_data_matches_dorm_and_assistant_contract(self):
        raw = _ASSIGNMENT_ASSET.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), rules.SOURCE_SHA256["WeddingAssignmentCfg.lua"])
        client = plain(read_constant_return("WeddingAssignmentCfg", raw))
        expected = {4: (2022, 1), 6: (410001, 1), 7: (410002, 2)}
        for hero_id in rules.OATH_HEROES:
            for index, (condition, need) in expected.items():
                with self.subTest(hero=hero_id, index=index):
                    ident = hero_id * 100 + index
                    row = client[str(ident)]
                    local = rules.OATH_TASKS[ident]
                    self.assertEqual((row["hero_id"], row["condition"], row["need"]),
                                     (hero_id, condition, need))
                    self.assertEqual(row["additional_parameter"], [hero_id])
                    self.assertEqual((local["hero_id"], local["condition"], local["need"]),
                                     (hero_id, condition, need))

    def test_cold_initialization_restores_only_occupied_private_dorms(self):
        hero_id = 1049
        ident = hero_id * 100 + 4
        archive_id = oath._archive_for_hero(hero_id)
        for room_id, expected in ((5, 0), (6, 1), (67, 1), (68, 0)):
            with self.subTest(room_id=room_id):
                values = _values(hero_id, 1, room_id=room_id)
                values[14503]["assignment_list"] = _assignment_rows(hero_id, 1)
                values[58001]["dorm"] = [{"id": room_id, "archives_id": [archive_id]}]
                _provider, assignments = oath.oath_initialization(values)
                row = next(task for task in assignments["assignment_list"] if task["id"] == ident)
                self.assertEqual(row["progress"], expected)
                self.assertEqual(row["complete_flag"], 0)

        wrong_occupant = _values(hero_id, 1)
        wrong_occupant[58001]["dorm"] = [{"id": 6, "archives_id": [9999]}]
        _provider, assignments = oath.oath_initialization(wrong_occupant)
        row = next(task for task in assignments["assignment_list"] if task["id"] == ident)
        self.assertEqual(row["progress"], 0)

    def test_gift_and_distinct_login_days_survive_cold_restore_and_allow_claim(self):
        values = _values(progress={104905: 20, 104908: 1})
        values[24009]["user_chapter_list"] = [{"id": 1031731, "clear_times": 1}]
        own = values[14009]

        gift = dorm.make_transaction(
            58136, {"hero_id": 1049, "furniture": [{"id": 951001, "num": 1}]}, _NOW,
        )
        self.assertIsNotNone(gift)
        after_gift = _replay_role_events(values, [gift])
        self.assertEqual(after_gift[14503]["send_type"], 0)
        gift_task = next(row for row in after_gift[14503]["assignment_list"] if row["id"] == 104906)
        self.assertEqual(gift_task["progress"], 1)
        cold_gift_replay = _replay_role_events(values, [gift])
        self.assertEqual(cold_gift_replay[14503], after_gift[14503])

        day_one, assignments = _apply_login_observation(after_gift, "2026-11-27", "2026-11-26")
        self.assertEqual(next(row for row in assignments["assignment_list"] if row["id"] == 104907)["progress"], 1)
        after_gift[14503] = assignments

        # A cold projector on the already-recorded day relies on the durable
        # actual-login day gate; a later, non-adjacent day adds one cumulative day.
        same_day, same_day_assignments = _apply_login_observation(
            after_gift, "2026-11-27", "2026-11-27",
        )
        self.assertNotIn("oath_notifications", same_day)
        self.assertEqual(same_day_assignments, after_gift[14503])
        next_day, assignments = _apply_login_observation(after_gift, "2026-11-30", "2026-11-27")
        self.assertEqual(len(next_day["oath_notifications"]), 1)
        after_gift[14503] = assignments
        assistant_task = next(row for row in assignments["assignment_list"] if row["id"] == 104907)
        self.assertEqual(assistant_task["progress"], 2)

        phase_two = sorted(ident for ident, rule in rules.OATH_TASKS.items()
                           if rule["hero_id"] == 1049 and rule["level"] == 2)
        claim = oath.make_business_transaction(14512, {"id": phase_two}, _NOW + 100)
        claimant = oath.Projector(after_gift)
        balances, sources = {}, {}
        claimant.apply(claim, own, after_gift, balances, sources)
        response = claimant.private_response_dto()["response"]
        self.assertEqual(response["result"], 0)
        self.assertEqual(response["reward_list"], [
            {"id": 2939, "num": 1}, {"id": 7202, "num": 1}, {"id": 9017, "num": 1},
        ])
        self.assertEqual(claimant._oath_state["heroes"][1049]["oath_level"], 3)


if __name__ == "__main__":
    unittest.main()
