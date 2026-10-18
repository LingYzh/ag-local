import copy
from pathlib import Path
import unittest
from unittest.mock import patch

from tools.research import build_own_account_candidate as candidate


HASH = "a" * 64


def record(command, message, values):
    return {"command": command, "message": message, "values": values}


def synthetic_snapshot():
    before_records = [
        record(10503, "p10_pb.sc_10503", {"timestamp": 1_800_000_000, "verify_timestamp": 316800}),
        record(17009, "p17_pb.sc_17009", {
            "material_list": [{"id": 7, "num": 40}, {"id": 6, "num": 60}],
            "untouched_field": "history-value",
        }),
        record(15009, "p15_pb.sc_15009", {"currency_list": [{"id": 8, "num": 50}]}),
        record(53001, "p53_pb.sc_53001", {
            "achievement_list": [{"id": 9, "progress": 1, "achieve_time": 2}],
        }),
        record(11013, "p11_pb.sc_11013", {
            "year": 2026, "month": 10, "day": 17, "sign_list": [16],
        }),
        record(11015, "p11_pb.sc_11015", {
            "activity_id": 4400101, "sign_count": 4, "last_sign_time": 1_700_000_000,
        }),
        record(34023, "p34_pb.sc_34023", {"is_sign": 0}),
        record(14009, "p14_pb.sc_14009", {
            "hero_info_list": [{
                "hero_base_info": {
                    "id": 1084, "using_skin": 1084, "battle_using_skin": 1184,
                },
                "unlocked_skin": [{"skin_id": 1184}],
            }],
        }),
        record(32009, "p32_pb.sc_32009", {
            "poster_girl": 1084,
            "poster_background_id": 6200,
            "poster_background_list": [{"id": 6100}],
        }),
        record(12029, "p12_pb.sc_12029", {"id": 7}),
        record(19029, "p19_pb.sc_19029", {
            "brief_friend_list": [{"id": 12345}],
            "unrelated_history_field": "keep-this-field",
        }),
    ]
    marker = record(10201, "p10_pb.sc_10201", {
        "timestamp": 1_800_000_010, "verify_timestamp": 316800,
    })
    return {
        "after_observed_updates": {
            "completeness": "observed_updates_recovered",
            "state": {
                "materials": {
                    7: {"id": 7, "num": 12},
                    6: {"id": 6, "num": 21},
                },
                "currencies": {8: {"id": 8, "num": 50}},
                "achievements": {9: {"id": 9, "progress": 3, "achieve_time": 4}},
                "daily_sign": {"year": 2026, "month": 10, "day": 17, "sign_list": [16, 17]},
                "weekly_sign": {"activity_id": 4400101, "sign_count": 5, "last_sign_time": 1_800_000_000},
                "monthly_card": {"is_sign": 1},
            },
            "unresolved": [],
            "pending_transactions": [],
        },
        "before_claim": {"records": before_records},
        "initial_marker": marker,
        "source": {"capture_sha256": "c" * 64},
    }


def synthetic_assets():
    tables = {
        "HeroCfg.lua": {"1084": {"id": 1084}},
        "SkinCfg.lua": {
            "1084": {"hero": 1084},
            "1184": {"hero": 1084},
        },
    }
    scenes = {
        "6000": {"default_music": 4},
        "6100": {"default_music": 5},
        "6200": {"default_music": 6},
    }
    music = {"4": {}, "5": {}, "6": {}, "7": {}}

    def table(name, _root):
        if name == "HomeSceneSettingCfg.lua":
            return copy.deepcopy(scenes)
        if name == "MusicRecordCfg.lua":
            return copy.deepcopy(music)
        raise AssertionError(f"unexpected configuration table: {name}")

    return tables, table


class BuildOwnAccountCandidateTests(unittest.TestCase):
    def setUp(self):
        self.tables, self.table_loader = synthetic_assets()
        self.patches = [
            patch.object(candidate, "load_assets", return_value=(self.tables, {})),
            patch.object(candidate, "table", side_effect=self.table_loader),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    def build(self, snapshot):
        return candidate.build(
            snapshot,
            snapshot_sha256=HASH,
            session_config_sha256="b" * 64,
            asset_root=Path("synthetic-assets"),
        )

    def test_overlays_recovered_state_without_mutating_source_or_clock_history(self):
        snapshot = synthetic_snapshot()
        original = copy.deepcopy(snapshot)
        content, seed, plan = self.build(snapshot)

        records = seed["records"]
        by_command = {item["command"]: item["values"] for item in records}
        self.assertEqual(
            [item["num"] for item in by_command[17009]["material_list"]],
            [12, 21],
        )
        self.assertEqual(by_command[17009]["untouched_field"], "history-value")
        self.assertEqual(by_command[15009]["currency_list"], [{"id": 8, "num": 50}])
        self.assertEqual(by_command[53001]["achievement_list"], [{"id": 9, "progress": 3, "achieve_time": 4}])
        self.assertEqual(by_command[11013]["sign_list"], [16, 17])
        self.assertEqual(by_command[11015]["sign_count"], 5)
        self.assertEqual(by_command[11015]["last_sign_time"], 1_800_000_000)
        self.assertEqual(by_command[34023]["is_sign"], 1)
        self.assertEqual(by_command[19029]["brief_friend_list"], [])
        self.assertEqual(by_command[19029]["unrelated_history_field"], "keep-this-field")
        self.assertEqual(by_command[10503], original["before_claim"]["records"][0]["values"])
        self.assertEqual(by_command[10201], original["initial_marker"]["values"])
        self.assertEqual(snapshot, original)

        self.assertEqual(records[-1]["command"], 10201)
        self.assertEqual(plan["items"][-1]["command"], 10201)
        self.assertEqual(
            [item["provider"] for item in plan["items"] if item["command"] in (10503, 10201)],
            ["clock", "clock"],
        )
        self.assertEqual(content["allowed_hero_skins"]["1084"], [1084, 1184])
        self.assertEqual(content["allowed_scenes"], [6000, 6100, 6200])

    def test_rejects_any_snapshot_with_unrecovered_updates(self):
        cases = (
            ("partial completeness", lambda snap: snap["after_observed_updates"].update(completeness="partial_not_final")),
            ("unresolved update", lambda snap: snap["after_observed_updates"]["unresolved"].append({"reason": "synthetic"})),
            ("pending transaction", lambda snap: snap["after_observed_updates"]["pending_transactions"].append({"index": 1})),
        )
        for label, mutate in cases:
            with self.subTest(label=label):
                snapshot = synthetic_snapshot()
                mutate(snapshot)
                with self.assertRaisesRegex(ValueError, "snapshot-updates-incomplete"):
                    self.build(snapshot)

    def test_rejects_selected_skin_not_in_hero_owned_skins(self):
        snapshot = synthetic_snapshot()
        hero = snapshot["before_claim"]["records"][7]["values"]["hero_info_list"][0]["hero_base_info"]
        hero["using_skin"] = 9999
        with self.assertRaisesRegex(ValueError, "selected-skin-not-owned"):
            self.build(snapshot)

    def test_rejects_owned_skin_configured_for_another_hero(self):
        snapshot = synthetic_snapshot()
        self.tables["SkinCfg.lua"]["1184"]["hero"] = 9999
        with self.assertRaisesRegex(ValueError, "skin-hero-configuration-mismatch"):
            self.build(snapshot)

    def test_rejects_unknown_current_scene(self):
        snapshot = synthetic_snapshot()
        snapshot["before_claim"]["records"][8]["values"]["poster_background_id"] = 6299
        with self.assertRaisesRegex(ValueError, "unknown-current-scene"):
            self.build(snapshot)

    def test_rejects_unknown_current_music(self):
        snapshot = synthetic_snapshot()
        original_table = self.table_loader

        def missing_music(name, root):
            result = original_table(name, root)
            if name == "MusicRecordCfg.lua":
                result.pop("5")
            return result

        with patch.object(candidate, "table", side_effect=missing_music):
            with self.assertRaisesRegex(ValueError, "unknown-current-music"):
                self.build(snapshot)


if __name__ == "__main__":
    unittest.main()
