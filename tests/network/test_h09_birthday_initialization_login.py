"""Birthday projection on authenticated generated SQLite account logins."""
from datetime import datetime, timezone
import importlib
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for directory in (ROOT, NETWORK_TESTS):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from v5_server.business import h07_account_snapshot as account
from v5_server.business import h08_profile as profile
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.business.h09_history import HistoryView

def _load_sql_test_helpers():
    previous_tests = sys.modules.get("tests")
    previous_network = sys.modules.get("tests.network")
    tests_package = types.ModuleType("tests")
    tests_package.__path__ = [str(ROOT / "tests")]
    network_package = types.ModuleType("tests.network")
    network_package.__path__ = [str(NETWORK_TESTS)]
    sys.modules["tests"] = tests_package
    sys.modules["tests.network"] = network_package
    try:
        fresh = importlib.import_module("test_h09_fresh_core_sql")
        sqlite_fixture = importlib.import_module("test_h09_newbie_v3_sql")
    finally:
        if previous_tests is None:
            sys.modules.pop("tests", None)
        else:
            sys.modules["tests"] = previous_tests
        if previous_network is None:
            sys.modules.pop("tests.network", None)
        else:
            sys.modules["tests.network"] = previous_network
    return fresh._core_factory_namespace, sqlite_fixture._ModernSqlFixture


_core_factory_namespace, _ModernSqlFixture = _load_sql_test_helpers()


NOW = int(datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc).timestamp())


class BirthdayInitializationLoginTests(unittest.TestCase):
    def test_packaged_game_listener_admits_birthday_setting(self):
        from tools.lab.local_service_binding import CORE_AUTHENTICATION_HANDLERS
        from v5_server.business.h07_local_initialization import STAGE_CONTRACT

        self.assertIn(12030, STAGE_CONTRACT.authentication_handlers)
        self.assertEqual(STAGE_CONTRACT.authentication_handlers, CORE_AUTHENTICATION_HANDLERS)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.namespace = _core_factory_namespace(
            Path(self.temp.name), NOW, seizure_enabled=True,
        )
        self.addCleanup(
            setattr, self.namespace["auth"], "NOW",
            self.namespace["previous_auth_now"],
        )
        self.fixtures = []

    def fixture(self, *, skip):
        fixture = _ModernSqlFixture(self.namespace, skip=skip)
        self.fixtures.append(fixture)
        self.addCleanup(fixture.close)
        return fixture

    def assert_single_birthday(self, fixture, frames, expected):
        packets = [frame for frame in frames if frame.command == 12033]
        self.assertEqual(len(packets), 1)
        fixture.assert_frame_roundtrip(packets[0])
        value = fixture.plan._codec.decode("p12_pb.sc_12033", packets[0].body)
        self.assertEqual(value, expected)
        return packets[0]

    def test_missing_seed_projection_adds_one_unset_packet_for_both_fresh_paths(self):
        for skip in (False, True):
            with self.subTest(skip_prologue=skip):
                fixture = self.fixture(skip=skip)
                self.assertIs(
                    account.configured_fresh_policy(fixture.plan._seed),
                    account.FRESH_POLICY_V13,
                )
                source_commands = [row["command"] for row in fixture.plan._seed["records"]]
                self.assertNotIn(12033, source_commands)

                frames = fixture.open()
                packet = self.assert_single_birthday(fixture, frames, {"month": 0, "day": 0})
                commands = [frame.command for frame in frames]
                self.assertLess(commands.index(12033), commands.index(17009))
                self.assertLess(commands.index(12033), commands.index(10201))

                fixture.cold()
                cold_packet = self.assert_single_birthday(
                    fixture, fixture.init_frames, {"month": 0, "day": 0},
                )
                self.assertEqual(cold_packet.body, packet.body)

    def test_existing_birthday_date_is_preserved_in_real_login_response(self):
        fixture = self.fixture(skip=False)
        records = list(fixture.plan._provider_records)
        position = next(index for index, row in enumerate(records)
                        if row["command"] == 12033)
        records[position] = dict(records[position], values={"month": 6, "day": 10})
        fixture.plan._provider_records = tuple(records)

        frames = fixture.open()
        packet = self.assert_single_birthday(fixture, frames, {"month": 6, "day": 10})
        commands = [frame.command for frame in frames]
        self.assertLess(commands.index(12033), commands.index(17009))
        self.assertLess(commands.index(12033), commands.index(10201))

    def test_setting_rpc_is_replayable_idempotent_atomic_and_projects_after_cold_open(self):
        fixture = self.fixture(skip=False)
        records = list(fixture.plan._provider_records)
        position = next(index for index, row in enumerate(records)
                        if row["command"] == 12033)
        records[position] = dict(records[position], values={"month": 6, "day": 10})
        fixture.plan._provider_records = tuple(records)

        login_frames = fixture.open()
        self.assert_single_birthday(fixture, login_frames, {"month": 6, "day": 10})
        initial = fixture.plan._settings_store.snapshot()
        initial_revision = initial["revision"]

        response, frames, _request = fixture.call(12030, {"month": 2, "day": 29})
        self.assertEqual(response, {"result": 0})
        self.assertEqual([frame.command for frame in frames], [12031])
        state = fixture.plan._settings_store.snapshot()
        self.assertEqual(state["revision"], initial_revision + 1)
        self.assertEqual(len(state["role_transactions"]), len(initial["role_transactions"]) + 1)
        transaction = state["role_transactions"][-1]
        self.assertEqual(transaction["kind"], "profile_birthday")
        self.assertEqual(transaction["request"], {"month": 2, "day": 29})
        birthday = profile.birthday_state_from_store(
            {"month": 6, "day": 10}, fixture.plan._sqlite_runtime.store,
        )
        self.assertEqual((birthday["month"], birthday["day"]), (2, 29))
        self.assertEqual(birthday["first_set_at"], NOW)
        self.assertEqual(birthday["latest_set_at"], NOW)
        self.assertEqual(birthday["first_set_on"].isoformat(), "2026-11-20")
        self.assertEqual(birthday["latest_set_on"].isoformat(), "2026-11-20")

        duplicate, _frames, _request = fixture.call(12030, {"month": 2, "day": 29})
        self.assertEqual(duplicate, {"result": 0})
        self.assertEqual(fixture.plan._settings_store.snapshot(), state)

        invalid, _frames, _request = fixture.call(12030, {"month": 2, "day": 30})
        self.assertEqual(invalid, {"result": 2})
        self.assertEqual(fixture.plan._settings_store.snapshot(), state)

        store = fixture.plan._settings_store
        with patch.object(store, "commit_role_transaction",
                          side_effect=SettingsStoreError("settings-store-role-revision-conflict")):
            conflict, _frames, _request = fixture.call(12030, {"month": 3, "day": 31})
        self.assertEqual(conflict, {"result": 2})
        self.assertEqual(store.snapshot(), state)

        self.namespace["auth"].NOW = NOW + 1
        fixture.plan._clock = lambda: NOW + 1
        changed, _frames, _request = fixture.call(12030, {"month": 7, "day": 2})
        self.assertEqual(changed, {"result": 0})
        changed_state = store.snapshot()
        birthday = profile.birthday_state_from_store(
            {"month": 6, "day": 10}, fixture.plan._sqlite_runtime.store,
        )
        self.assertEqual((birthday["month"], birthday["day"]), (7, 2))
        self.assertEqual(birthday["first_set_at"], NOW)
        self.assertEqual(birthday["latest_set_at"], NOW + 1)
        self.assertEqual(birthday["first_set_on"].isoformat(), "2026-11-20")
        self.assertEqual(birthday["latest_set_on"].isoformat(), "2026-11-20")

        fixture.cold()
        self.assert_single_birthday(
            fixture, fixture.init_frames, {"month": 7, "day": 2},
        )

    def test_fresh_unset_account_first_setting_cold_recovers_leap_day(self):
        fixture = self.fixture(skip=True)
        frames = fixture.open()
        self.assert_single_birthday(fixture, frames, {"month": 0, "day": 0})
        before = fixture.plan._settings_store.snapshot()

        response, _frames, _request = fixture.call(12030, {"month": 2, "day": 29})
        self.assertEqual(response, {"result": 0})
        after = fixture.plan._settings_store.snapshot()
        self.assertEqual(after["revision"], before["revision"] + 1)
        birthday = profile.birthday_state_from_store(
            {"month": 0, "day": 0}, fixture.plan._sqlite_runtime.store,
        )
        self.assertEqual((birthday["month"], birthday["day"]), (2, 29))
        self.assertEqual(birthday["first_set_at"], NOW)
        self.assertEqual(birthday["latest_set_at"], NOW)
        self.assertEqual(birthday["first_set_on"].isoformat(), "2026-11-20")

        fixture.cold()
        self.assert_single_birthday(
            fixture, fixture.init_frames, {"month": 2, "day": 29},
        )

    def test_indexed_birthday_reads_and_other_requests_never_scan_history(self):
        fixture = self.fixture(skip=False)
        store = fixture.plan._sqlite_runtime.store
        def birthday_query_count(calls, *, latest):
            if latest:
                return sum(call.args[0] == "role"
                           and call.kwargs.get("kinds") == ["profile_birthday"]
                           for call in calls)
            return sum(call.args[0] == "role"
                       and call.kwargs.get("kind") == "profile_birthday"
                       for call in calls)

        with patch.object(
                HistoryView, "__iter__",
                side_effect=AssertionError("birthday history scan")), \
                patch.object(store, "query_facts", wraps=store.query_facts) as first_query, \
                patch.object(store, "query_latest_facts",
                             wraps=store.query_latest_facts) as latest_query:
            self.assert_single_birthday(
                fixture, fixture.open(), {"month": 0, "day": 0},
            )
            initial_first_reads = birthday_query_count(
                first_query.call_args_list, latest=False,
            )
            initial_latest_reads = birthday_query_count(
                latest_query.call_args_list, latest=True,
            )
            self.assertGreater(initial_first_reads, 0)
            self.assertGreater(initial_latest_reads, 0)
            response, _frames, _request = fixture.call(
                12030, {"month": 3, "day": 15},
            )
            self.assertEqual(response, {"result": 0})
            setting_first_reads = birthday_query_count(
                first_query.call_args_list, latest=False,
            )
            setting_latest_reads = birthday_query_count(
                latest_query.call_args_list, latest=True,
            )
            self.assertEqual(setting_first_reads, initial_first_reads + 1)
            self.assertEqual(setting_latest_reads, initial_latest_reads + 1)

            pools = next(row["values"]["draw_info_list"]
                         for row in fixture.plan._seed["records"]
                         if row["command"] == 16015)
            draw, _frames, _request = fixture.call(16012, {"id": pools[0]["id"]})
            self.assertEqual(draw["result"], 0)
            self.assertEqual(
                birthday_query_count(first_query.call_args_list, latest=False),
                setting_first_reads,
            )
            self.assertEqual(
                birthday_query_count(latest_query.call_args_list, latest=True),
                setting_latest_reads,
            )
            birthday_reads = [
                call for call in first_query.call_args_list
                if call.args[0] == "role"
                and call.kwargs.get("kind") == "profile_birthday"
            ] + [
                call for call in latest_query.call_args_list
                if call.args[0] == "role"
                and call.kwargs.get("kinds") == ["profile_birthday"]
            ]
            self.assertTrue(all(call.kwargs.get("limit") == 1
                                for call in birthday_reads))

            fixture.cold()
            self.assert_single_birthday(
                fixture, fixture.init_frames, {"month": 3, "day": 15},
            )

    def test_login_supplements_preserve_generated_sqlite_draw_pool_queries(self):
        fixture = self.fixture(skip=True)
        fixture.open()
        pools = next(row["values"]["draw_info_list"] for row in fixture.plan._seed["records"]
                     if row["command"] == 16015)
        self.assertEqual(len(pools), 6)
        for pool in pools:
            reply, _, _ = fixture.call(16012, {"id": pool["id"]})
            self.assertEqual(reply["result"], 0, pool["id"])


if __name__ == "__main__":
    unittest.main()
