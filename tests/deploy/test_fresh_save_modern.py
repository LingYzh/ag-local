from __future__ import annotations

import copy
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import unittest

from tools.deploy.fresh_save import build as build_default, build_modern_fresh_save as build_modern_export
from v5_server.business.h07_account_snapshot import (
    FRESH_POLICY,
    FRESH_POLICY_V10,
    FRESH_POLICY_V11,
    FRESH_PRESET,
    FRESH_PRESET_V8,
    FRESH_PRESET_V9,
    InitializationError,
    OwnAccountPlan,
    SCHEMA_SHA256,
    _build_fresh_save,
    build_modern_fresh_save,
    configured_fresh_policy,
    fresh_digest,
    fresh_encode,
)
from v5_server.business.h09_newbie_v3_data import OFFER_TASK_IDS

SCHEMA = (
    Path(__file__).resolve().parents[2]
    / "v5_server/artifacts/app307-resource321-static/schema.json"
).read_bytes()
NOW = datetime(2026, 11, 16, 0, 0, 0, tzinfo=timezone.utc)


def _plan(artifacts: dict, session: str) -> OwnAccountPlan:
    return OwnAccountPlan(
        SCHEMA,
        fresh_encode(artifacts["content"]),
        fresh_encode(artifacts["seed"]),
        fresh_encode(artifacts["plan"]),
        session_config_sha256=session,
    )


def _replace_record(artifacts: dict, command: int, mutate) -> dict:
    changed = copy.deepcopy(artifacts)
    record = next(row for row in changed["seed"]["records"] if row["command"] == command)
    mutate(record["values"])
    return changed


class ModernFreshSaveTests(unittest.TestCase):
    def test_old_defaults_and_pinned_v10_artifacts_are_unchanged(self) -> None:
        self.assertIs(FRESH_PRESET, FRESH_PRESET_V8)
        self.assertIs(FRESH_POLICY, FRESH_POLICY_V10)
        self.assertEqual(
            fresh_digest(FRESH_PRESET_V8),
            "525a870ee932684cdb657a29d6bf4c1eb7737e05e56d4446cbef8734e7fad3a9",
        )
        self.assertEqual(
            fresh_digest(FRESH_POLICY_V10),
            "f0dd1de035c56c41511ebb367a636081de44e6458547c6c5c949fe98b005e18e",
        )

        normal = _build_fresh_save(
            FRESH_PRESET_V8, "a" * 64, "Player", False, SCHEMA,
            policy=FRESH_POLICY_V10, now=NOW,
        )
        skipped = _build_fresh_save(
            FRESH_PRESET_V8, "c" * 64, "Player", True, SCHEMA,
            policy=FRESH_POLICY_V10, now=NOW,
        )
        self.assertEqual(fresh_digest(normal), "ed0bb981541e6adb87db7c59269e559bc84cb382c0acf8a52d5d188e4587a55a")
        self.assertEqual(fresh_digest(skipped), "9a79b862e8140bd246559ad0f9269cf992bec5c9edec8af958ea0583676d817f")

        default = build_default(FRESH_PRESET, "e" * 64, "Player", False, SCHEMA, now=NOW)
        self.assertEqual(default["seed"]["initialization_policy_sha256"], fresh_digest(FRESH_POLICY_V10))
        self.assertIn(59001, [row["command"] for row in default["seed"]["records"]])
        self.assertNotIn(59011, [row["command"] for row in default["seed"]["records"]])

    def test_modern_factory_builds_dormant_provider_and_bound_catalogs(self) -> None:
        self.assertEqual(
            FRESH_PRESET_V9,
            {**FRESH_PRESET_V8, "format_version": 9, "newbie_version": 3, "newbie_provider": 59011},
        )
        self.assertEqual(FRESH_PRESET_V9["format_version"], 9)
        self.assertEqual(FRESH_PRESET_V9["newbie_version"], 3)
        self.assertEqual(FRESH_PRESET_V9["newbie_provider"], 59011)
        self.assertEqual(FRESH_POLICY_V11["format_version"], 11)
        self.assertEqual(FRESH_POLICY_V11["newbie_version"], 3)
        self.assertEqual(FRESH_POLICY_V11["newbie_provider"], 59011)
        self.assertEqual(FRESH_POLICY_V11["newbie_sign_policy"], "modern-v3-actual-day-native-signs")
        self.assertEqual(FRESH_POLICY_V11["newbie_sign_rules_sha256"], "72a43fe4d983ec665b42784db8a90655a98fba48f52d54a98f379249db6dcc8f")
        self.assertEqual(FRESH_POLICY_V11["newbie_data_sha256"], "ef96576d47e35202f78a3269ce813270893d4f81f90f8927aaa90c4416690140")
        self.assertEqual(FRESH_POLICY_V11["newbie_task_catalog_sha256"], "cf08c468199674802c1b92aaad956d51ebf9166c2e07f961dbe8ffb91645056f")
        self.assertEqual(FRESH_POLICY_V11["newbie_completion_policy"], "frozen-apc-completion-v1")
        self.assertEqual(FRESH_POLICY_V11["newbie_completion_deadline"], 2461420799)
        self.assertEqual(FRESH_POLICY_V11["newbie_offer_completion_policy"], "retain-activity-until-all15-offers-claimed")
        self.assertIs(configured_fresh_policy({"initialization_policy_sha256": fresh_digest(FRESH_POLICY_V10)}), FRESH_POLICY_V10)

        old_by_skip = {}
        for skip, session in ((False, "a" * 64), (True, "c" * 64)):
            old_by_skip[skip] = _build_fresh_save(
                FRESH_PRESET_V8, session, "Player", skip, SCHEMA,
                policy=FRESH_POLICY_V10, now=NOW,
            )

        for skip, sessions in ((False, ("a" * 64, "b" * 64)), (True, ("c" * 64, "d" * 64))):
            old = old_by_skip[skip]
            old_commands = [row["command"] for row in old["seed"]["records"]]
            for session in sessions:
                with self.subTest(skip=skip, session=session[0]):
                    artifacts = build_modern_fresh_save(session, "Player", skip, SCHEMA, now=NOW)
                    self.assertIs(build_modern_export, build_modern_fresh_save)
                    self.assertEqual(artifacts["seed"]["session_config_sha256"], session)
                    self.assertEqual(artifacts["seed"]["preset_sha256"], fresh_digest(FRESH_PRESET_V9))
                    self.assertEqual(artifacts["seed"]["initialization_policy_sha256"], fresh_digest(FRESH_POLICY_V11))
                    self.assertIs(configured_fresh_policy(artifacts["seed"]), FRESH_POLICY_V11)

                    records = {row["command"]: row["values"] for row in artifacts["seed"]["records"]}
                    self.assertNotIn(59001, records)
                    self.assertEqual(records[59011], {
                        "completed_time": 0,
                        "trigger_time": 0,
                        "max_phase": 1,
                        "version_id": 3,
                        "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0},
                        "newbie_level_reward": {"received_level_list": []},
                        "got_pt_id_list": [],
                    })
                    modern_commands = [row["command"] for row in artifacts["seed"]["records"]]
                    expected_commands = [59011 if command == 59001 else command for command in old_commands]
                    self.assertEqual(modern_commands, expected_commands)
                    self.assertEqual(modern_commands.index(59011), old_commands.index(59001))

                    old_records = {row["command"]: row["values"] for row in old["seed"]["records"]}
                    for command, value in records.items():
                        if command != 59011:
                            self.assertEqual(fresh_encode(value), fresh_encode(old_records[command]))
                    self.assertIn("hero-story-rules", artifacts["progression"]["source_sha256"])
                    self.assertEqual(
                        artifacts["progression"]["source_sha256"]["hero-story-rules"],
                        FRESH_POLICY_V11["hero_story_rules_sha256"],
                    )
                    self.assertFalse(set(OFFER_TASK_IDS) & {
                        row["id"] for row in records[28001]["assignment_list"]
                    })

                    plan = _plan(artifacts, session)
                    for row in plan._seed["records"]:
                        plan._codec.encode(row["message"], row["values"])
                    plan.configure_progression(fresh_encode(artifacts["progression"]), fresh_digest(artifacts["progression"]))
                    plan.configure_navigation(fresh_encode(artifacts["navigation"]), fresh_digest(artifacts["navigation"]))

        self.assertIs(configured_fresh_policy({"initialization_policy_sha256": fresh_digest(FRESH_POLICY_V11)}), FRESH_POLICY_V11)
        self.assertIsNone(configured_fresh_policy({"format_version": 6, "initialization_policy_sha256": "0" * 64}))
        self.assertIsNone(configured_fresh_policy([]))

    def test_v11_rejects_policy_preset_provider_and_sign_tampering(self) -> None:
        session = "f" * 64
        artifacts = build_modern_fresh_save(session, "Player", False, SCHEMA, now=NOW)

        bad_policy = copy.deepcopy(artifacts)
        bad_policy["seed"]["initialization_policy_sha256"] = fresh_digest(FRESH_POLICY_V10)
        with self.assertRaises(InitializationError):
            _plan(bad_policy, session)

        unknown_policy = copy.deepcopy(artifacts)
        unknown_policy["seed"]["initialization_policy_sha256"] = "0" * 64
        with self.assertRaises(InitializationError):
            _plan(unknown_policy, session)

        bad_preset = copy.deepcopy(artifacts)
        bad_preset["seed"]["preset_sha256"] = fresh_digest(FRESH_PRESET_V8)
        with self.assertRaises(InitializationError):
            _plan(bad_preset, session)

        bad_content = copy.deepcopy(artifacts)
        bad_content["content"]["initialization_policy_sha256"] = fresh_digest(FRESH_POLICY_V10)
        with self.assertRaises(InitializationError):
            _plan(bad_content, session)

        bad_record = copy.deepcopy(artifacts)
        modern_record = next(row for row in bad_record["seed"]["records"] if row["command"] == 59011)
        modern_record["command"] = 59001
        modern_record["message"] = "p59_pb.sc_59001"
        with self.assertRaises(InitializationError):
            _plan(bad_record, session)

        for field_mutator in (
            lambda values: values.__setitem__("version_id", 2),
            lambda values: values.__setitem__("max_phase", 2),
            lambda values: values.__setitem__("completed_time", 1),
            lambda values: values.__setitem__("trigger_time", 1),
            lambda values: values["newbie_sign"].__setitem__("now_sign_times", 1),
            lambda values: values["newbie_sign"].__setitem__("last_sign_timestamp", 1),
            lambda values: values["newbie_level_reward"].__setitem__("received_level_list", [20]),
            lambda values: values.__setitem__("got_pt_id_list", [1]),
        ):
            bad_provider = _replace_record(artifacts, 59011, field_mutator)
            with self.subTest(provider=field_mutator), self.assertRaises(InitializationError):
                _plan(bad_provider, session)

        plan = _plan(artifacts, session)
        bad_stories = copy.deepcopy(artifacts["progression"])
        bad_stories["normal_stories"][0]["minimum_exp"] += 1
        with self.assertRaises(InitializationError):
            plan.configure_progression(fresh_encode(bad_stories), fresh_digest(bad_stories))

        bad_source = copy.deepcopy(artifacts["progression"])
        bad_source["source_sha256"]["local-policy"] = "0" * 64
        bad_source_raw = fresh_encode(bad_source)
        from v5_server.business.h07_progression import ProgressionCatalog
        with self.assertRaises(InitializationError):
            ProgressionCatalog(
                bad_source_raw,
                hashlib.sha256(bad_source_raw).hexdigest(),
                codec=plan._codec,
                seed_records=plan._seed["records"],
                seed_sha256=plan._settings_binding["seed_sha256"],
                session_config_sha256=session,
                schema_sha256=SCHEMA_SHA256,
            )

        plan = _plan(artifacts, session)
        bad_nested_policy = copy.deepcopy(artifacts["navigation"])
        bad_nested_policy["backhome_details"]["policy_sha256"] = fresh_digest(FRESH_POLICY_V10)
        with self.assertRaises(InitializationError):
            plan.configure_navigation(
                fresh_encode(bad_nested_policy), fresh_digest(bad_nested_policy)
            )

        with self.assertRaises(ValueError):
            _build_fresh_save(
                FRESH_PRESET_V8, session, "Player", False, SCHEMA,
                policy=FRESH_POLICY_V11, now=NOW,
            )

        tampered_preset = copy.deepcopy(FRESH_PRESET_V9)
        tampered_preset["newbie_version"] = 2
        with self.assertRaises(ValueError):
            _build_fresh_save(
                tampered_preset, session, "Player", False, SCHEMA,
                policy=FRESH_POLICY_V11, now=NOW,
            )

        tampered_policy = copy.deepcopy(FRESH_POLICY_V11)
        tampered_policy["newbie_provider"] = 59001
        with self.assertRaises(ValueError):
            _build_fresh_save(
                FRESH_PRESET_V9, session, "Player", False, SCHEMA,
                policy=tampered_policy, now=NOW,
            )


if __name__ == "__main__":
    unittest.main()
