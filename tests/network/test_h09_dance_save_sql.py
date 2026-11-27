"""Private dance edits through authenticated PC requests and cold SQLite login."""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_vehicle_ball_sql import sql_fixture_namespace
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.network.framing import ClientFrame


class DanceSaveSQLiteTests(TestCase):
    def test_fresh_editor_save_replace_delete_cold_and_retry(self):
        ns = sql_fixture_namespace()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        ns["OUT"] = Path(temp.name)
        auth, fresh = ns["auth"], ns["fresh"]
        self.addCleanup(setattr, auth, "NOW", auth.NOW)
        auth.NOW = ns["NOW"]
        with patch.object(fresh, "build_fresh_save", side_effect=lambda preset, *args, **kwargs:
                          fresh.build_sqlite_fresh_save(*args, **kwargs)), patch.object(
                              fresh, "FRESH_POLICY", fresh.FRESH_POLICY_V13), patch.object(
                                  fresh, "FRESH_PRESET", fresh.FRESH_PRESET_V10):
            path, _, inputs, config = ns["prepare"](True)
        cleanup = ExitStack()
        self.addCleanup(cleanup.close)

        def login():
            cleanup.close()
            plan, session = auth.make_plan(inputs, config, path / "save.sqlite3")
            cleanup.callback(plan.close)
            self.assertEqual(fresh.configured_fresh_policy(plan._seed)["format_version"], 13)
            game, _ = auth.authenticate(plan, session)
            cleanup.callback(game.close)
            frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
            game.responses_sent(frames)
            providers = [frame for frame in frames if frame.command == 58195]
            self.assertLessEqual(len(providers), 1)
            value = plan._codec.decode("p58_pb.sc_58195", providers[0].body) if providers else {}
            return plan, game, value

        plan, game, original = login()
        index = 0

        def request(command, **values):
            nonlocal index
            index += 1
            body = plan._codec.encode(f"p58_pb.cs_{command}", values)
            frames = game.handle(ClientFrame(command, index, game._highest_server_index, body, 8))
            game.responses_sent(frames)
            self.assertEqual([f.command for f in frames], [command + 1])
            return plan._codec.decode(f"p58_pb.sc_{command + 1}", frames[0].body)["result"]

        row = dict(pos=10, base_sequence=dict(scene_id=105, music_id=1004, action_id_list=[0, 1001] * 4))
        self.assertEqual(request(58198, sequence=row), 0)
        rev = plan._sqlite_runtime.store.revision
        self.assertEqual(request(58198, sequence=row), 0)
        self.assertEqual(plan._sqlite_runtime.store.revision, rev)
        plan, game, recovered = login()
        self.assertIn(row, recovered["sequence_list"])
        self.assertEqual(request(58198, sequence=row), 0)
        self.assertEqual(plan._sqlite_runtime.store.revision, rev)
        row["base_sequence"]["scene_id"] = 101
        with patch.object(plan._sqlite_runtime.store, "commit", side_effect=StoreError("test-fault")):
            with self.assertRaises(InitializationError):
                request(58198, sequence=row)
        plan, game, after_failure = login()
        self.assertEqual(after_failure, recovered)
        self.assertEqual(request(58198, sequence=row), 0)
        plan, game, updated = login()
        self.assertIn(row, updated["sequence_list"])
        self.assertEqual(request(58200, pos=10), 0)
        plan, game, deleted = login()
        self.assertEqual(deleted, original)
        rev = plan._sqlite_runtime.store.revision
        self.assertNotEqual(request(58200, pos=10), 0)
        self.assertEqual(plan._sqlite_runtime.store.revision, rev)
        self.assertEqual(request(58198, sequence=row), 0)
