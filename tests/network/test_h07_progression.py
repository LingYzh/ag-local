from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(NETWORK_TESTS) not in sys.path:
    sys.path.insert(0, str(NETWORK_TESTS))

import test_h07_account_snapshot as account_fixtures
import test_h07_navigation as navigation_fixtures
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import (
    CURRENT_BUNDLE_SHA256,
    InitializationError,
)
from v5_server.business.h07_progression import ProgressionCatalog, handle_progression_rpc
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.network.codec import Codec


SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
SESSION_SHA256 = "e" * 64


def _json_bytes(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode("utf-8")


class FakeStore:
    def __init__(self, value=None):
        self.value = {
            "story_completions": [], "trust_unlocks": {}, "relation_unlocks": {}
        } if value is None else copy.deepcopy(value)

    def snapshot(self):
        return copy.deepcopy(self.value)


class FakePlan:
    def __init__(self, catalog, settings=None):
        self._progression_catalog = catalog
        self._settings_store = FakeStore(settings)
        self._trust_mood_factory = lambda allowed: min(allowed)
        self._seed = {"records": [
            {"command": 12001, "values": {"story_list": []}},
            {"command": 14009, "values": {"archives": []}},
            {"command": 52001, "values": {"plot_info": [], "inbetweening_info": []}},
        ]}


class FakeConnection:
    def __init__(self, catalog, settings=None):
        self._plan = FakePlan(catalog, settings)
        self.decoded = None
        self.rejected = None
        self.encoded = None

    def _decode_owned_rpc(self, frame, message, code, fields):
        self.decode_args = (message, code, fields)
        return self.decoded

    def _reject(self, command, code):
        self.rejected = (command, code)
        raise InitializationError(code)

    def _owned_hero_ids(self):
        return {1084, 2000, 3000}

    def _encode_owned_rpc_reply(self, frame, response_command, response_message,
                                event_code, *, setting=None, response_values=None,
                                notifications=None):
        self.encoded = {
            "response_command": response_command,
            "response_message": response_message,
            "event_code": event_code,
            "setting": setting,
            "response_values": response_values,
            "notifications": notifications,
            "frame": frame,
        }
        return (self.encoded,)


class H07ProgressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema_raw = SCHEMA_PATH.read_bytes()
        cls.codec = Codec(cls.schema_raw, SCHEMA_SHA256)

    def setUp(self):
        self.content, self.seed, _plan = account_fixtures._artifacts(self.codec)
        self.seed_records = self.seed["records"]
        self.seed_sha256 = hashlib.sha256(_json_bytes(self.seed)).hexdigest()
        self.value = {
            "format_version": 1,
            "tuple": {"version": "5.3.1", "app": 307, "resource": 321},
            "schema_sha256": SCHEMA_SHA256,
            "session_config_sha256": SESSION_SHA256,
            "seed_sha256": self.seed_sha256,
            "bundle_sha256": CURRENT_BUNDLE_SHA256,
            "source_sha256": {"HeroTools.lua": "c" * 64},
            "normal_stories": [
                {"story_id": 720001, "archive_id": 880001, "minimum_exp": 10,
                 "picture_ids": [33001, 33002]},
                {"story_id": 720002, "archive_id": 880001, "minimum_exp": 10,
                 "picture_ids": []},
            ],
            "trust_heroes": [
                {"hero_id": 1084, "archive_id": 880001, "minimum_exp": 10}
            ],
            "moods": [1, 2, 3],
            "relations": [
                {"node_id": 94001, "hero_id": 1084, "tier": 1, "groups": [2, 4]}
            ],
        }
        self.catalog = self.catalog_for(self.value)

    def make_authenticated_runtime(self, store_path):
        fixture = account_fixtures.H07OwnAccountSnapshotTests("runTest")
        fixture.setUpClass()
        fixture.setUp()
        fixture.plan.close()
        seed = copy.deepcopy(fixture.seed)
        plan_value = copy.deepcopy(fixture.plan_value)

        summary = account_fixtures._minimum_message(self.codec, "p30_pb.sc_30001")
        summary.update({"total_number": 3, "unread_number": 1})
        extra_records = [
            account_fixtures._record(self.codec, 30001, summary),
            account_fixtures._record(self.codec, 12001, {"story_list": []}),
            account_fixtures._record(self.codec, 52001, {"plot_info": [], "inbetweening_info": []}),
        ]
        for record in extra_records:
            seed["records"].insert(-1, record)
            plan_value["items"].insert(-1, {
                "command": record["command"], "message": record["message"],
                "provider": "snapshot",
            })
        fixture.seed = seed
        fixture.plan_value = plan_value
        fixture.plan = fixture.make_plan(seed=seed, plan=plan_value)
        self.addCleanup(fixture.plan.close)

        nav_value = navigation_fixtures._catalog_value(
            self.codec,
            session_sha256=fixture.plan._settings_binding["session_config_sha256"],
            seed_sha256=fixture.plan._settings_binding["seed_sha256"],
        )
        nav_raw = _json_bytes(nav_value)
        fixture.plan.configure_navigation(nav_raw, hashlib.sha256(nav_raw).hexdigest())

        progression_value = copy.deepcopy(self.value)
        progression_value["seed_sha256"] = fixture.plan._settings_binding["seed_sha256"]
        progression_raw = _json_bytes(progression_value)
        fixture.plan.configure_progression(
            progression_raw, hashlib.sha256(progression_raw).hexdigest()
        )
        fixture.plan._trust_mood_factory = lambda allowed: 2

        policy = {
            "format_version": 1,
            "capture_sha256": "a" * 64,
            "decoded_sha256": "b" * 64,
            "seed_sha256": fixture.plan._settings_binding["seed_sha256"],
            "archives": {"880001": [1]},
        }
        settings_value = {
            "format_version": 4,
            "path": str(store_path.resolve()),
            "binding": fixture.plan._settings_binding,
            "archive_text_policy": policy,
            "navigation_catalog_sha256": fixture.plan._navigation_catalog.sha256,
            "progression_catalog_sha256": fixture.plan._progression_catalog.sha256,
        }
        fixture.plan.configure_settings(_json_bytes(settings_value))
        game = fixture._authenticated_game()
        initial = game.handle(account_fixtures.ClientFrame(10200, 0, 0, b"", 8))
        return fixture, game, initial, nav_raw, progression_raw, settings_value

    def send_rpc(self, game, command, message, values, index, ack):
        body = self.codec.encode(message, values)
        return game.handle(account_fixtures.ClientFrame(command, index, ack, body, 8))

    def catalog_for(self, value, *, raw=None, expected=None, seed_records=None,
                    seed_hash=None, session_hash=SESSION_SHA256,
                    schema_hash=SCHEMA_SHA256, codec=None):
        raw = _json_bytes(value) if raw is None else raw
        return ProgressionCatalog(
            raw, hashlib.sha256(raw).hexdigest() if expected is None else expected,
            self.codec if codec is None else codec,
            self.seed_records if seed_records is None else seed_records,
            self.seed_sha256 if seed_hash is None else seed_hash,
            session_hash, schema_hash,
        )

    def test_catalog_binds_exact_schema_seed_session_and_allowlists(self):
        self.assertEqual(self.catalog.allowed_stories, {720001, 720002})
        self.assertEqual(self.catalog.allowed_trust_heroes, {1084})
        self.assertEqual(self.catalog.allowed_trust_moods, {1, 2, 3})
        self.assertEqual(self.catalog.allowed_relation_groups, {94001: {2, 4}})
        story_copy = self.catalog.story(720001)
        story_copy["picture_ids"].append(777)
        self.assertEqual(self.catalog.story(720001)["picture_ids"], [33001, 33002])
        relation_copy = self.catalog.relation(94001)
        relation_copy["groups"].append(5)
        self.assertEqual(self.catalog.relation(94001)["groups"], [2, 4])

        for field, replacement in (
            ("session_config_sha256", "f" * 64),
            ("seed_sha256", "a" * 64),
            ("schema_sha256", "d" * 64),
        ):
            value = copy.deepcopy(self.value)
            value[field] = replacement
            with self.subTest(field=field), self.assertRaises(InitializationError):
                self.catalog_for(value)

        with self.assertRaises(InitializationError):
            self.catalog_for(self.value, expected="0" * 64)

    def test_catalog_rejects_duplicates_nonfinite_extra_keys_and_unsorted_ids(self):
        with self.assertRaises(InitializationError):
            self.catalog_for(self.value, raw=b'{"format_version":1,"format_version":1}')
        with self.assertRaises(InitializationError):
            self.catalog_for(self.value, raw=b'{"value":1e999}')
        nonfinite = b'{"format_version":1e999}'
        with self.assertRaises(InitializationError):
            self.catalog_for(self.value, raw=nonfinite,
                             expected=hashlib.sha256(nonfinite).hexdigest())

        for mutate in (
            lambda value: value.update(extra=True),
            lambda value: value["normal_stories"].reverse(),
            lambda value: value["relations"][0].update(groups=[4, 2]),
            lambda value: value["trust_heroes"][0].update(hero_id=999999),
            lambda value: value["normal_stories"][0].update(archive_id=999999),
            lambda value: value["moods"].pop(),
            lambda value: value.update(moods=[True, 2, 3]),
            lambda value: value.update(moods=[1.0, 2, 3]),
            lambda value: value.update(tuple={"version": "5.3.1", "app": 307.0, "resource": 321}),
        ):
            value = copy.deepcopy(self.value)
            mutate(value)
            with self.subTest(value=value), self.assertRaises(InitializationError):
                self.catalog_for(value)

        oversized = b" " * (256 * 1024 + 1)
        with self.assertRaises(InitializationError):
            self.catalog_for(self.value, raw=oversized,
                             expected=hashlib.sha256(oversized).hexdigest())

    def test_overlay_merges_read_progress_and_preserves_existing_collection_flags(self):
        values = {
            14009: copy.deepcopy(self.seed_records[3]["values"]),
            12001: {"story_list": [720000]},
            52001: {
                "plot_info": [{"id": 720001, "is_view": 0}],
                "inbetweening_info": [{"id": 33001, "is_receive": 1, "is_view": 1}],
            },
        }
        settings = {
            "story_completions": [720001],
            "trust_unlocks": {"1084": 2},
            "relation_unlocks": {"94001": [2]},
        }
        self.catalog.apply_overlays(values, settings)
        own = values[14009]
        hero = next(row for row in own["hero_info_list"] if row["hero_base_info"]["id"] == 1084)
        trust = hero["trust"]
        self.assertEqual((trust["level"], trust["exp"], trust["mood"]), (1, 0, 2))
        self.assertIn({"tier": 1, "upgrade_complete_list": [2]}, trust["relation"]["tier_list"])
        archive = next(row for row in own["archives"] if row["archive_id"] == 880001)
        self.assertEqual(archive["video_list"], [720001])
        self.assertEqual(values[12001]["story_list"], [720000, 720001])
        self.assertEqual(values[52001]["plot_info"], [{"id": 720001, "is_view": 1}])
        self.assertEqual(values[52001]["inbetweening_info"][0],
                         {"id": 33001, "is_receive": 1, "is_view": 1})
        self.assertEqual(values[52001]["inbetweening_info"][1],
                         {"id": 33002, "is_receive": 0, "is_view": 0})
        self.assertEqual(self.seed_records[3]["values"]["archives"][0].get("video_list"), None)

    def test_chapter_cutscene_does_not_reorder_existing_plot_projection(self):
        own = copy.deepcopy(self.seed_records[3]["values"])
        archive_id = min(self.catalog._archive_index)
        # Missing seed rows are appended from the completion set; this set
        # shape catches order drift when the chapter ID is added.
        existing_stories = [
            1_667_886_637, 2_687_478_992, 2_772_315_795, 3_615_028_395,
        ]
        for story_id in existing_stories:
            self.catalog._story_index[story_id] = {
                "story_id": story_id,
                "archive_id": archive_id,
                "minimum_exp": 0,
                "picture_ids": [],
            }
        self.catalog.enable_role_story_rules(own)

        def projected(story_ids):
            values = {
                14009: copy.deepcopy(own),
                12001: {"story_list": []},
                52001: {"plot_info": [], "inbetweening_info": []},
            }
            self.catalog.apply_overlays(values, {
                "story_completions": story_ids,
                "trust_unlocks": {},
                "relation_unlocks": {},
            })
            return values

        before = projected(existing_stories)
        after = projected(sorted([*existing_stories, 103_000_101]))

        self.assertEqual(after[12001]["story_list"], sorted(
            [*existing_stories, 103_000_101],
        ))
        self.assertEqual(after[52001], before[52001])

    def test_story_completion_is_allowlisted_idempotent_and_pushes_only_new_projection(self):
        connection = FakeConnection(self.catalog)
        connection.decoded = {"story_id": 720001}
        frame = account_fixtures.ClientFrame(12002, 1, 7, b"", 8)
        result = handle_progression_rpc(connection, frame)
        self.assertEqual(result[0]["response_command"], 12003)
        self.assertEqual(result[0]["event_code"], "local_story_completed")
        self.assertEqual(result[0]["setting"], ("story_completions", ([720001],)))
        self.assertEqual([item[0] for item in result[0]["notifications"]], [52027, 52011])

        connection = FakeConnection(self.catalog, {"story_completions": [720001]})
        connection.decoded = {"story_id": 720001}
        result = handle_progression_rpc(connection, frame)
        self.assertIsNone(result[0]["setting"])
        self.assertEqual(result[0]["notifications"], [])

        connection = FakeConnection(self.catalog)
        connection.decoded = {"story_id": 720003}
        with self.assertRaises(InitializationError):
            handle_progression_rpc(connection, frame)

    def test_archive_then_story_completion_does_not_repeat_projection_and_keeps_existing_picture_flags(self):
        connection = FakeConnection(self.catalog)
        connection._plan._seed["records"][2]["values"]["inbetweening_info"] = [
            {"id": 33001, "is_receive": 1, "is_view": 1}
        ]
        connection.decoded = {"archive_id": 880001, "video_list": [720001]}
        archive_frame = account_fixtures.ClientFrame(14104, 1, 7, b"", 8)
        archive_result = handle_progression_rpc(connection, archive_frame)
        self.assertEqual([item[0] for item in archive_result[0]["notifications"]], [52027, 52011])
        self.assertEqual(
            archive_result[0]["notifications"][1][2]["inbetweening_info"],
            [{"id": 33002, "is_receive": 0, "is_view": 0}],
        )
        self.assertEqual(set(archive_result[0]["notifications"][1][2]), {"inbetweening_info"})

        connection._plan._settings_store.value["story_completions"] = [720001]
        connection.decoded = {"story_id": 720001}
        story_frame = account_fixtures.ClientFrame(12002, 2, 8, b"", 8)
        story_result = handle_progression_rpc(connection, story_frame)
        self.assertEqual(story_result[0]["event_code"], "local_story_completed")
        self.assertIsNone(story_result[0]["setting"])
        self.assertEqual(story_result[0]["notifications"], [])

    def test_archive_read_requires_matching_catalog_archive_and_persists_new_ids(self):
        connection = FakeConnection(self.catalog)
        connection.decoded = {"archive_id": 880001, "video_list": [720001]}
        frame = account_fixtures.ClientFrame(14104, 1, 7, b"", 8)
        result = handle_progression_rpc(connection, frame)
        self.assertEqual(result[0]["response_command"], 14105)
        self.assertEqual(result[0]["setting"], ("story_completions", ([720001],)))
        self.assertEqual([item[0] for item in result[0]["notifications"]], [52027, 52011])

        connection.decoded = {"archive_id": 880001, "video_list": [720003]}
        with self.assertRaises(InitializationError):
            handle_progression_rpc(connection, frame)

    def test_trust_unlock_generates_one_allowed_mood_and_reuses_persisted_mood(self):
        connection = FakeConnection(self.catalog)
        moods = []
        connection._plan._trust_mood_factory = lambda allowed: moods.append(tuple(allowed)) or 2
        connection.decoded = {"hero_id": 1084}
        frame = account_fixtures.ClientFrame(73020, 1, 7, b"", 8)
        result = handle_progression_rpc(connection, frame)
        self.assertEqual(result[0]["response_command"], 73021)
        self.assertEqual(result[0]["response_values"], {"result": 0, "mood": 2})
        self.assertEqual(result[0]["setting"], ("trust_unlock", (1084, 2)))
        self.assertEqual(moods, [(1, 2, 3)])

        connection = FakeConnection(self.catalog, {"trust_unlocks": {"1084": 2}})
        connection.decoded = {"hero_id": 1084}
        result = handle_progression_rpc(connection, frame)
        self.assertIsNone(result[0]["setting"])
        self.assertEqual(result[0]["response_values"]["mood"], 2)

        seeded_high_trust = copy.deepcopy(self.seed_records)
        own = next(row["values"] for row in seeded_high_trust if row["command"] == 14009)
        hero = next(row for row in own["hero_info_list"] if row["hero_base_info"]["id"] == 1084)
        hero["trust"]["level"] = 2
        catalog = self.catalog_for(self.value, seed_records=seeded_high_trust)
        with self.assertRaises(InitializationError) as caught:
            catalog.effective_trust(1084, {"trust_unlocks": {"1084": 2}})
        self.assertEqual(caught.exception.code, "progression-trust-overlay-seed-conflict")

    def test_relation_unlock_checks_catalog_group_and_effective_trust_tier(self):
        frame = account_fixtures.ClientFrame(73016, 1, 7, b"", 8)
        connection = FakeConnection(
            self.catalog, {"trust_unlocks": {"1084": 2}, "relation_unlocks": {}}
        )
        connection.decoded = {"id": 94001, "group_index": 2}
        result = handle_progression_rpc(connection, frame)
        self.assertEqual(result[0]["response_command"], 73017)
        self.assertEqual(result[0]["setting"], ("relation_unlock", (94001, 2)))

        connection = FakeConnection(self.catalog)
        connection.decoded = {"id": 94001, "group_index": 2}
        with self.assertRaises(InitializationError) as caught:
            handle_progression_rpc(connection, frame)
        self.assertEqual(caught.exception.code, "progression-relation-tier-locked")

        connection = FakeConnection(
            self.catalog, {"trust_unlocks": {"1084": 2}, "relation_unlocks": {}}
        )
        connection.decoded = {"id": 94001, "group_index": 3}
        with self.assertRaises(InitializationError):
            handle_progression_rpc(connection, frame)

    def test_rpc_requires_storage_and_safely_ignores_non_integer_command(self):
        connection = FakeConnection(self.catalog)
        connection._plan._settings_store = None
        connection.decoded = {"story_id": 720001}
        frame = account_fixtures.ClientFrame(12002, 1, 7, b"", 8)
        with self.assertRaises(InitializationError) as caught:
            handle_progression_rpc(connection, frame)
        self.assertEqual(caught.exception.code, "progression-settings-store-required")

        malformed = account_fixtures.ClientFrame([], 1, 7, b"", 8)
        self.assertIsNone(handle_progression_rpc(connection, malformed))

    def test_real_authenticated_connection_runs_four_rpcs_with_transactional_push_indices(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "progression.json"
            fixture, game, initial, _nav, _progression, _settings = self.make_authenticated_runtime(path)
            ack = len(initial)
            next_index = 1
            seen_server_indices = []

            first = self.send_rpc(
                game, 14104, "p14_pb.cs_14104",
                {"archive_id": 880001, "video_list": [720001]}, next_index, ack,
            )
            self.assertEqual([frame.command for frame in first], [52027, 52011, 14105])
            self.assertEqual([frame.index for frame in first], [0, 0, 1])
            self.assertEqual([frame.server_index for frame in first],
                             list(range(ack + 1, ack + 4)))
            seen_server_indices.extend(frame.server_index for frame in first)
            ack = first[-1].server_index

            second = self.send_rpc(
                game, 12002, "p12_pb.cs_12002", {"story_id": 720001}, 2, ack
            )
            self.assertEqual([frame.command for frame in second], [12003])
            self.assertEqual(second[0].server_index, ack + 1)
            seen_server_indices.append(second[0].server_index)
            ack = second[0].server_index

            third = self.send_rpc(
                game, 14104, "p14_pb.cs_14104",
                {"archive_id": 880001, "video_list": [720002]}, 3, ack,
            )
            self.assertEqual([frame.command for frame in third], [52027, 14105])
            self.assertEqual([frame.index for frame in third], [0, 3])
            self.assertEqual(third[-1].server_index, ack + 2)
            seen_server_indices.extend(frame.server_index for frame in third)
            ack = third[-1].server_index

            fourth = self.send_rpc(
                game, 73020, "p73_pb.cs_73020", {"hero_id": 1084}, 4, ack,
            )
            self.assertEqual([frame.command for frame in fourth], [73021])
            self.assertEqual(self.codec.decode("p73_pb.sc_73021", fourth[0].body),
                             {"result": 0, "mood": 2})
            seen_server_indices.append(fourth[0].server_index)
            ack = fourth[0].server_index

            fifth = self.send_rpc(
                game, 73016, "p73_pb.cs_73016", {"id": 94001, "group_index": 2}, 5, ack,
            )
            self.assertEqual([frame.command for frame in fifth], [73017])
            self.assertEqual([frame.server_index for frame in fifth], [ack + 1])
            seen_server_indices.append(fifth[0].server_index)
            self.assertEqual(seen_server_indices,
                             list(range(len(initial) + 1, len(initial) + 9)))

            state = fixture.plan._settings_store.snapshot()
            self.assertEqual(state["story_completions"], [720001, 720002])
            self.assertEqual(state["trust_unlocks"], {"1084": 2})
            self.assertEqual(state["relation_unlocks"], {"94001": [2]})
            event_codes = [event.code for event in game.events if event.command in (12002, 14104, 73020, 73016)]
            self.assertEqual(event_codes, [
                "local_archive_story_read", "local_story_completed", "local_archive_story_read",
                "local_trust_unlocked", "local_relation_unlocked",
            ])
            fixture.plan.close()

    def test_real_connection_save_failure_leaves_request_and_server_sequences_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture, game, initial, _nav, _progression, _settings = self.make_authenticated_runtime(
                Path(directory) / "progression.json"
            )
            ack = len(initial)
            before = (game._last_request_index, game._last_ack,
                      game._next_server_index, game._highest_server_index)
            body = self.codec.encode("p12_pb.cs_12002", {"story_id": 720001})
            frame = account_fixtures.ClientFrame(12002, 1, ack, body, 8)
            with patch.object(fixture.plan._settings_store, "commit_story_completions",
                              side_effect=SettingsStoreError("progression-test-save-failure")):
                with self.assertRaises(InitializationError):
                    game.handle(frame)
            after = (game._last_request_index, game._last_ack,
                     game._next_server_index, game._highest_server_index)
            self.assertEqual(after, before)
            self.assertEqual(fixture.plan._settings_store.snapshot()["story_completions"], [])
            self.assertEqual(game.events[-1].code, "progression-test-save-failure")
            fixture.plan.close()

    def test_new_authenticated_plan_restores_all_progression_overlays(self):
        with tempfile.TemporaryDirectory() as directory:
            store_path = Path(directory) / "progression.json"
            fixture, game, initial, nav_raw, progression_raw, settings_value = (
                self.make_authenticated_runtime(store_path)
            )
            ack = len(initial)
            replies = []
            for index, command, message, values in (
                (1, 12002, "p12_pb.cs_12002", {"story_id": 720001}),
                (2, 73020, "p73_pb.cs_73020", {"hero_id": 1084}),
                (3, 73016, "p73_pb.cs_73016", {"id": 94001, "group_index": 2}),
            ):
                replies.extend(self.send_rpc(game, command, message, values, index, ack))
                ack = replies[-1].server_index

            fixture.plan.close()

            restarted_fixture, restarted_game, restarted_initial, _nav2, _prog2, _settings2 = (
                self.make_authenticated_runtime(store_path)
            )
            bodies = {
                frame.command: frame
                for frame in restarted_initial
            }
            # Initialization stays bound to the exact same seed and catalog; only the
            # mutable store is reopened, so provider fields must reflect its overlays.
            provider_12001 = next(
                self.codec.decode("p12_pb.sc_12001", frame.body)
                for frame in restarted_initial if frame.command == 12001
            )
            provider_52001 = self.codec.decode(
                "p52_pb.sc_52001", bodies[52001].body
            )
            provider_14009 = next(
                self.codec.decode("p14_pb.sc_14009", frame.body)
                for frame in restarted_initial if frame.command == 14009
            )
            self.assertIn(720001, provider_12001["story_list"])
            self.assertIn({"id": 720001, "is_view": 1}, provider_52001["plot_info"])
            archive = next(row for row in provider_14009["archives"] if row["archive_id"] == 880001)
            self.assertIn(720001, archive["video_list"])
            hero = next(row for row in provider_14009["hero_info_list"]
                        if row["hero_base_info"]["id"] == 1084)
            self.assertEqual((hero["trust"]["level"], hero["trust"]["exp"], hero["trust"]["mood"]),
                             (1, 0, 2))
            self.assertIn({"tier": 1, "upgrade_complete_list": [2]},
                          hero["trust"]["relation"]["tier_list"])
            restarted_fixture.plan.close()


if __name__ == "__main__":
    unittest.main()
