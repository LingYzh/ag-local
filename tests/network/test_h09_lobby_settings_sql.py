"""Verify native lobby preference writes through login, rollback and cold recovery."""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_vehicle_ball_sql import sql_fixture_namespace
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.network.framing import ClientFrame


class LobbySettingsSQLiteTests(TestCase):
    def setUp(self):
        ns = sql_fixture_namespace()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        ns["OUT"] = Path(temp.name)
        auth = ns["auth"]
        self.addCleanup(setattr, auth, "NOW", auth.NOW)
        auth.NOW = ns["NOW"]
        path, _, inputs, config = ns["prepare"](True)
        sessions = ExitStack()
        self.addCleanup(sessions.close)

        def login():
            sessions.close()
            plan, session = auth.make_plan(inputs, config, path / "save.sqlite3")
            if getattr(self, 'scene_inputs', False):
                from copy import deepcopy
                from v5_server.business.h08_oath_story_reads import _blank_hero
                records = [dict(row) for row in plan._provider_records]
                by_id = {row['command']: row for row in records}
                profile = deepcopy(by_id[32009]['values'])
                profile['poster_background_list'] += [
                    {'id': scene, 'obtain_time': 1, 'lasted_time': 0} for scene in (6022, 6049)]
                by_id[32009]['values'] = profile
                partner = dict(_blank_hero(1049), oath=True, oath_time=1)
                oath = {'hero_oath': [partner]}
                if 14501 in by_id:
                    by_id[14501]['values'] = oath
                else:
                    message = 'p14_pb.sc_14501'
                    records.append({'command': 14501, 'message': message, 'values': oath})
                    plan._items = (*plan._items, (14501, 'snapshot', message))
                plan._provider_records = tuple(records)
            sessions.callback(plan.close)
            game, _ = auth.authenticate(plan, session)
            sessions.callback(game.close)
            frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
            game.responses_sent(frames)
            self.view_packets = [plan._codec.decode("p32_pb.sc_32011", frame.body)
                                 for frame in frames if frame.command == 32011]
            packet, = [f for f in frames if f.command == 32009]
            return plan, game, plan._codec.decode("p32_pb.sc_32009", packet.body)

        self.login = login
        self.plan, self.game, self.initial = login()
        seq = 0
        def request(command, data):
            nonlocal seq
            seq += 1
            plan, game = self.plan, self.game
            body = plan._codec.encode(f"p32_pb.cs_{command}", data)
            frames = game.handle(ClientFrame(command, seq, game._highest_server_index, body, 8))
            game.responses_sent(frames)
            self.assertEqual([f.command for f in frames], [command + 1])
            return plan._codec.decode(f"p32_pb.sc_{command + 1}", frames[0].body)["result"]

        self.request = request

    def cold_open(self):
        self.plan, self.game, profile = self.login()
        return profile

    def test_random_display_partial_groups_cold_restore_and_atomic_reject(self):
        def record(group, model, ids):
            return {"random_type": group, "random_model": model, "random_list": ids,
                    "show_hero_dressing_scene": 0, "routine_hero_dressing_scene": 0}

        skin = record(1, 11, [1084])
        scene = record(2, 21, [6000, 6100])
        request = self.request
        self.assertEqual(request(32122, {"random_info_list": [skin, scene]}), 0)
        self.assertEqual(request(32126, {"type": 1, "show_hero_dressing_scene": 1}), 0)
        self.assertEqual(request(32128, {"type": 1, "routine_hero_dressing_scene": 1}), 0)
        self.assertEqual(request(32130, {"type": 2, "random_list": [6100]}), 0)
        self.assertEqual(request(32124, {"type": 2, "model": 10}), 0)
        updated = dict(skin, show_hero_dressing_scene=1, routine_hero_dressing_scene=1)
        other = record(2, 10, [6100])
        self.assertEqual(self.cold_open()["random_info"], [updated, other])
        revision = self.plan._sqlite_runtime.store.revision
        self.assertEqual(request(32122, {"random_info_list": [updated]}), 0)
        self.assertEqual(request(32122, {}), 0)
        self.assertNotEqual(request(32122, {"random_info_list": [skin, record(2, 1, [99999])]}), 0)
        self.assertNotEqual(request(32124, {"type": 1, "model": 19}), 0)
        self.assertEqual(self.plan._sqlite_runtime.store.revision, revision)
        self.assertEqual(request(32130, {"type": 1}), 0)
        del updated["random_list"]  # Native encoding omits an empty repeated field.
        self.assertEqual(self.cold_open()["random_info"], [updated, other])

    def test_native_special_view_oath_gate_cold_restore_and_failure(self):
        self.scene_inputs = True
        self.cold_open()
        def scene_rows():
            payload, = self.view_packets
            return {row['poster_background_id']: row for row in payload['sub_poster_background_list']}
        def select(scene, view):
            return self.request(32134, {'poster_background_id': scene, 'sub_poster_background': view})
        rows = scene_rows()
        self.assertEqual(rows[6049]['sub_background_list'], [604901, 604902])
        self.assertEqual(rows[6022]['sub_background_list'], [602201])
        self.assertNotIn(6057, rows)
        revision = self.plan._sqlite_runtime.store.revision
        self.assertNotEqual(select(6022, 602202), 0)
        self.assertNotEqual(select(6057, 605701), 0)
        self.assertNotEqual(select(6049, 602201), 0)
        self.assertEqual(self.plan._sqlite_runtime.store.revision, revision)
        self.assertEqual(select(6049, 604902), 0)
        self.assertEqual(self.plan._sqlite_runtime.store.revision, revision + 1)
        self.assertEqual(select(6049, 604902), 0)
        self.assertEqual(self.plan._sqlite_runtime.store.revision, revision + 1)
        self.cold_open()
        self.assertEqual(scene_rows()[6049]['current_sub_background'], 604902)
        with patch.object(self.plan._sqlite_runtime.store, 'commit', side_effect=StoreError('fault')):
            with self.assertRaises(InitializationError):
                select(6049, 604901)
        self.cold_open()
        self.assertEqual(scene_rows()[6049]['current_sub_background'], 604902)

    def test_options_layout_retry_reset_and_cold_login(self):
        request, initial, plan = self.request, self.initial, self.plan
        opts = {"pattern_id": 2, "pattern_scope": 0, "entry_time": 3, "switch_frequency": 2}
        rows = [{"module_id": i, "module_location_x": 2**32-1, "module_location_y": i,
                 "module_size": size} for i, size in [(3, 3333), (1, 6666), (2, 10000)]]
        self.assertNotEqual(initial["table_setting"], opts)
        self.assertEqual(request(32068, {"info": opts}), 0)
        self.assertEqual(request(32070, {"module": rows}), 0)
        revision = self.plan._sqlite_runtime.store.revision
        self.assertEqual(request(32068, {"info": opts}), 0)
        self.assertEqual(request(32070, {"module": rows}), 0)
        for invalid in [rows[:2], [rows[0], rows[0], rows[2]],
                        [dict(rows[0], module_size=3332), *rows[1:]]]:
            self.assertNotEqual(request(32070, {"module": invalid}), 0)
        self.assertNotEqual(request(32068, {"info": dict(opts, pattern_id=3)}), 0)
        self.assertEqual(self.plan._sqlite_runtime.store.revision, revision)
        with patch.object(plan._sqlite_runtime.store, "commit", side_effect=StoreError("fault")):
            with self.assertRaises(InitializationError):
                request(32070, {})
        restored = self.cold_open()
        self.assertEqual(restored, dict(initial, table_setting=opts, table_setting_module=rows))
        self.assertEqual(request(32070, {}), 0)
        reset = self.cold_open()
        self.assertEqual(reset.get("table_setting_module", []), [])
        self.assertEqual(reset["table_setting"], opts)
        revision = self.plan._sqlite_runtime.store.revision
        self.assertEqual(request(32070, {}), 0)
        self.assertEqual(self.plan._sqlite_runtime.store.revision, revision)
