"""Quanzhou login, native RPC, battle, and SQLite replay evidence."""
from copy import deepcopy
from itertools import count
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h09_quanzhou as engine
from v5_server.business import h09_quanzhou_adapter as adapter
from v5_server.business import h09_quanzhou_data as data
from v5_server.business import h09_quanzhou_projector as mode
from v5_server.business.h08_battle_session import BattleSessions
from v5_server.business.h07_account_snapshot import InitializationError, OwnAccountPlan
from v5_server.business.h09_confirmed_effects import verify_reconstruction
from v5_server.business.h09_sqlite_store import StoreError
from tools.deploy.migrate_sqlite_save import canonical
from tools.deploy import migrate_sqlite_save
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame
from v5_server.network.battle_report import ModeReport


from tests.network.test_h09_vehicle_ball_sql import sql_fixture_namespace


class QuanzhouSqlTests(TestCase):
    def setUp(self):
        namespace = sql_fixture_namespace()
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.temp_root = Path(temporary.name)
        namespace["OUT"] = self.temp_root / "primary"
        namespace["OUT"].mkdir()
        self.prepare_factory = namespace["prepare"]
        self.auth = namespace["auth"]
        self.old_auth_now = self.auth.NOW
        self.addCleanup(setattr, self.auth, "NOW", self.old_auth_now)
        self.auth.NOW = namespace["NOW"]
        fresh = namespace['fresh']
        class CurrentPreset:
            FRESH_POLICY = fresh.FRESH_POLICY_V13
            FRESH_PRESET = fresh.FRESH_PRESET_V10
            def __getattr__(self, name):
                return getattr(fresh, name)
            def build_fresh_save(self, _preset, *args, **kwargs):
                return fresh.build_sqlite_fresh_save(*args, **kwargs)
        with patch.dict(namespace, fresh=CurrentPreset()):
            self.path, _, self.inputs, self.config = self.prepare_factory(True)
        self.legacy = {}
        self.plan, self.session = self.make_plan("save.sqlite3")
        self.open()

    def make_plan(self, filename):
        config = dict(self.config, path=str(self.path / filename))
        plan = OwnAccountPlan(
            self.inputs.artifact("schema"), self.inputs.artifact("content_config"),
            self.inputs.artifact("seed"), self.inputs.artifact("login_plan"),
            session_config_sha256=self.inputs.approved["artifacts"]["local_session_config"]["sha256"],
            clock=lambda: self.auth.NOW,
        )
        plan.configure_navigation(
            self.inputs.artifact("navigation_catalog"),
            self.inputs.approved["artifacts"]["navigation_catalog"]["sha256"],
        )
        plan.configure_progression(
            self.inputs.artifact("progression_catalog"),
            self.inputs.approved["artifacts"]["progression_catalog"]["sha256"],
        )
        plan.configure_settings(canonical(config))
        for row in plan._provider_records:
            if row["command"] in self.legacy:
                row["values"] = deepcopy(self.legacy[row["command"]])
        raw = self.inputs.artifact("local_session_config")
        _, session = self.auth._parse_local_session_config(
            raw, expected_mode=json.loads(raw)["mode"], broker_mode="authentication",
        )
        plan._gm_user_id = session.user_id
        self.addCleanup(plan.close)
        return plan, session

    def open(self):
        self.game, self.broker = self.auth.authenticate(self.plan, self.session)
        self.index = 0
        first_battle_id = getattr(self, "battle_id_start", 2**40)
        battle_ids = count(first_battle_id)
        self.plan._battle_sessions = BattleSessions(
            lambda owner: owner is self.game and self.game._state == "initialized",
            id_factory=lambda: next(battle_ids),
        )
        self.plan._battle_udp_port = 43127
        frames = self.handle(ClientFrame(10200, 0, 0, b"", 8))
        self.game.responses_sent(frames)
        self.login_frames = frames

    def handle(self, frame):
        with self.auth.forbid_scan()[0], self.auth.forbid_scan()[1]:
            return self.game.handle(frame)

    def call(self, command, request):
        self.index += 1
        message = f"p{command // 1000}_pb.cs_{command}"
        frame = ClientFrame(
            command, self.index, self.game._highest_server_index,
            self.plan._codec.encode(message, request), 8,
        )
        frames = self.handle(frame)
        self.game.responses_sent(frames)
        reply_command = command + 1
        reply = next((item for item in frames if item.command == reply_command), None)
        if reply is None:
            return None, frames, frame
        response = self.plan._codec.decode(
            f"p{reply_command // 1000}_pb.sc_{reply_command}", reply.body,
        )
        return response, frames, frame

    def provider(self, command):
        frame = next(item for item in self.login_frames if item.command == command)
        return self.plan._codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def projector(self):
        return self.plan._sqlite_runtime.role_state["gear_projectors"][mode.REPLAY_KEY]

    def quanzhou_transactions(self):
        return [row for row in self.plan._settings_store.snapshot()["role_transactions"]
                if row.get("kind") == mode.KIND]

    def cold(self):
        self.game.close()
        self.plan.close()
        filename = getattr(self, "cold_filename", "save.sqlite3")
        self.plan, self.session = self.make_plan(filename)
        self.open()

    def seed_legacy_completed_main(self):
        end_task = data.MAINS[11103]["end_task_id"]
        self.legacy = {
            79601: {"activity_id": data.ACTIVITY_ID},
            28801: {"quest_list": [{"id": 11103, "status": 3,
                "expired_timestamp": 0, "task_list": [{
                    "id": end_task, "status": 1, "progress": data.TASKS[end_task]["need"],
                }]}]},
            28837: {"sys_id_list": []},
            86035: {"data": {}},
        }

    def seed_legacy_sea_task(self):
        self.legacy = {
            79601: {"activity_id": data.ACTIVITY_ID},
            28801: {"quest_list": [{"id": 11103, "status": 3,
                "expired_timestamp": 0, "task_list": [{
                    "id": 11103901, "status": 0, "progress": 0,
                }]}]},
            28837: {"sys_id_list": []},
            86035: {"data": {}},
        }

    def test_sparse_legacy_login_silent_unlock_replay_and_cold_read(self):
        self.game.close()
        self.plan.close()
        self.seed_legacy_completed_main()
        self.plan, self.session = self.make_plan("save.sqlite3")
        self.open()

        self.assertEqual(self.provider(79601), {"activity_id": data.ACTIVITY_ID})
        self.assertEqual(self.provider(86035), {"data": {}})
        self.assertEqual(self.provider(28837), {})
        quest_list = self.provider(28801)["quest_list"]
        quest = next(row for row in quest_list if row["id"] == 11103)
        self.assertIn(data.MAINS[11103]["end_task_id"],
                      [row["id"] for row in quest["task_list"]])

        sys_id = next(iter(data.FUNCTIONS))
        result, frames, request = self.call(28834, {"sys_id": sys_id})
        self.assertIsNone(result)
        self.assertEqual(frames, ())
        self.assertEqual(self.projector().private_state_dto()["functions"], [sys_id])
        before = self.auth.summary(self.plan)
        with self.assertRaises(InitializationError):
            self.handle(request)
        self.assertEqual(self.auth.summary(self.plan), before)
        self.cold()

        result, frames, _ = self.call(28834, {"sys_id": sys_id})
        self.assertIsNone(result)
        self.assertEqual(frames, ())
        self.assertEqual(self.projector().private_state_dto()["functions"], [sys_id])
        self.assertEqual(len(self.quanzhou_transactions()), 2)
        self.cold()
        self.assertEqual(self.provider(28837), {"sys_id_list": [sys_id]})
        self.assertEqual(len(self.quanzhou_transactions()), 2)

    def test_native_unlock_push_is_silent_and_idempotent_across_cold_open(self):
        self.game.close()
        self.plan.close()
        self.seed_legacy_completed_main()
        self.plan, self.session = self.make_plan("save.sqlite3")
        self.open()
        sys_id = next(iter(data.FUNCTIONS))
        def push(ident):
            payload = self.plan._codec.encode('p28_pb.cs_28834', {'sys_id': ident})
            return self.handle(ClientFrame(28834, 0, self.game._highest_server_index, payload, 8))
        self.call(28822, {'quest_task_id': []})
        last = self.game._last_request_index
        self.assertEqual(push(sys_id), ())
        revision = self.plan._settings_store.snapshot()['revision']
        self.assertEqual(push(sys_id), ())
        self.assertEqual(push(999999), ())
        self.assertEqual(self.game._last_request_index, last)
        self.assertEqual(self.plan._settings_store.snapshot()['revision'], revision)
        self.call(28822, {'quest_task_id': []})
        self.cold()
        self.assertEqual(self.provider(28837), {'sys_id_list': [sys_id]})
        self.assertEqual(push(sys_id), ())
        self.assertEqual(len(self.quanzhou_transactions()), 1)

    def test_shared_login_preserves_other_activities_across_unlock_and_cold_open(self):
        self.game.close()
        self.plan.close()
        self.seed_legacy_completed_main()
        foreign_quest = {'id': 202, 'status': 3, 'expired_timestamp': 0,
                         'task_list': [{'id': 202001, 'status': 0, 'progress': 2}]}
        other_systems = [31364102, 31377101, 31364103, 31146101, 31361101, 31364101]
        self.legacy[28801]['quest_list'].insert(0, foreign_quest)
        self.legacy[28837]['sys_id_list'] = other_systems.copy()
        self.plan, self.session = self.make_plan("save.sqlite3")
        self.open()
        self.assertEqual(self.provider(28837)['sys_id_list'], other_systems)
        self.assertEqual(self.provider(28801)['quest_list'][0], foreign_quest)
        own_system = next(iter(data.FUNCTIONS))
        self.call(28834, {'sys_id': own_system})
        self.cold()
        self.assertEqual(self.provider(28837)['sys_id_list'], other_systems + [own_system])
        self.assertEqual(self.provider(28801)['quest_list'][0], foreign_quest)
        self.assertEqual(self.projector().private_state_dto()['functions'], [own_system])

    def test_fresh_login_has_native_activities_and_task_contract(self):
        from v5_server.business import h09_quanzhou_trial_data as trial_data
        from v5_server.business.h07_account_snapshot import (
            FRESH_POLICY_V13, configured_fresh_policy,
        )

        self.assertIs(configured_fresh_policy(self.plan._seed), FRESH_POLICY_V13)

        activity_rows = self.provider(11001)["activity_list"]
        by_id = {row["activity_id"]: row for row in activity_rows}
        parent = by_id[data.ACTIVITY_ID]
        child = by_id[data.CHILD_ACTIVITY_ID]
        self.assertEqual((parent["theme"], parent["template"]),
                         (int(data.CONTRACT["activity"]["activity_theme"]),
                          int(data.CONTRACT["activity"]["activity_template"])))
        self.assertEqual((child["theme"], child["template"]),
                         (int(data.CONTRACT["child_activity"]["activity_theme"]),
                          int(data.CONTRACT["child_activity"]["activity_template"])))
        self.assertIn(data.CHILD_ACTIVITY_ID, parent["sub_activity_id_list"])
        self.assertTrue(adapter.activity_open({11001: self.provider(11001)}, self.plan._now()))

        self.assertEqual(len(data.MAINS), 53)
        self.assertEqual(len(data.TASKS), 129)
        self.assertEqual(len(data.SAND_TASKS), 2)
        self.assertEqual(set(trial_data.TRIAL_IDS),
                         {10730002, 10720001, 10730101, 10740102, 10600002})
        self.assertEqual(self.provider(79601), {"activity_id": data.ACTIVITY_ID})
        qz_quests = self.provider(28801)["quest_list"]
        self.assertIn(11101, {row["id"] for row in qz_quests})
        self.assertTrue(all(row["id"] in data.MAINS for row in qz_quests))
        self.assertTrue(all(task["id"] in data.TASKS
                            for row in qz_quests for task in row["task_list"]))
        self.assertEqual(self.provider(86035), {"data": {}})
        self.assertEqual(self.provider(28837), {})

    def test_sand_battle_uses_native_trial_cards_and_survives_cold_read(self):
        from v5_server.business import h09_quanzhou_trial_data as trial_data
        from v5_server.business.h08_chapter19_map import trial_hero

        self.game.close()
        self.plan.close()
        self.config = migrate_sqlite_save.migrate(
            self.path / "profile.json", self.path / "sand.sqlite3", now=self.auth.NOW,
        )["config"]
        self.cold_filename = "sand.sqlite3"
        self.legacy = {
            79601: {"activity_id": data.ACTIVITY_ID},
            28801: {"quest_list": [
                {"id": 11104, "status": 9, "expired_timestamp": 0, "task_list": []},
                {"id": 11105, "status": 3, "expired_timestamp": 0, "task_list": [
                    {"id": task_id, "status": 1, "progress": 1}
                    for task_id in (11105000, 11105001, 11105002)
                ]},
            ]},
            28837: {"sys_id_list": []},
            86035: {"data": {}},
        }
        self.plan, self.session = self.make_plan("sand.sqlite3")
        self.open()
        config = data.SAND_BATTLES[5240221]
        refs = [{"hero_id": trial, "hero_type": 2}
                for hero_id, trial in config["hero_list"] if hero_id and trial]
        request = {"common_info": {
            "type": 85, "dest": 5240221, "activity_id": data.CHILD_ACTIVITY_ID,
            "battle_times": 1, "opts": [],
            "cooperate_unique_skill_id": 0, "cooperate_unique_skill_level": 0,
            "hero_list": refs,
            "mimir_info": [{"mimir_id": 0, "chip_list": [], "hero_id": 0,
                            "hero_chip_list": []}],
        }, "is_restarted_battle": 0}
        response, frames, _ = self.call(54030, request)
        self.assertEqual(response, {"result": 0})
        player_frame = next(frame for frame in frames if frame.command == 54003)
        player = self.plan._codec.decode("p54_pb.sc_54003", player_frame.body)
        cards = player["player_info"]["player_battle_info"]["hero_list"]
        expected = [trial_hero(trial_id, trial_data.TRIAL_DATA)
                    for hero_id, trial_id in config["hero_list"] if hero_id and trial_id]
        def wire_value(value):
            if type(value) is dict:
                return {key: wire_value(child) for key, child in value.items()
                        if child != []}
            if type(value) is list:
                return [wire_value(child) for child in value]
            return value
        self.assertEqual(cards, wire_value(expected))
        self.assertEqual([card["hero_base_info"]["id"] for card in cards],
                         [10730002, 10720001])

        session = self.plan._battle_sessions.current()
        self.plan._battle_sessions.ready(("qz-sand", 1), session.player_id, session.battle_id)
        self.plan._battle_sessions.accept_report(("qz-sand", 1), ModeReport(
            session.battle_id, session.player_id, 1, 65_000, (1,), (1,),
        ))
        settled, settle_frames, _ = self.call(54032, {"battle_id": session.battle_id})
        self.assertEqual(settled["result"], 0)
        self.assertEqual(settled["battle_result"].get("all_drop_list", []), [])
        self.assertEqual(settle_frames[-1].command, 54033)
        self.assertEqual(self.projector().private_state_dto()["tasks"][11105003]["progress"], 1)
        self.cold()
        self.assertEqual(self.projector().private_state_dto()["tasks"][11105003]["progress"], 1)

    def test_claim_receipt_and_new_request_idempotency(self):
        self.game.close()
        self.plan.close()
        self.seed_legacy_completed_main()
        self.plan, self.session = self.make_plan("save.sqlite3")
        self.open()
        rewards = [{"id": item, "num": amount} for item, amount in data.MAINS[11103]["reward"]]

        response, _, request = self.call(28820, {"quest_id_list": [11103]})
        self.assertEqual(response, {"result": 0, "reward_list": rewards})
        store = self.plan._settings_store.backend
        save_id = store.save_id
        receipt_key = canonical(["quanzhou-main-v1", save_id, [11103]]).decode("ascii")
        self.assertEqual(store.receipt(receipt_key)["result"], {"items": rewards})
        before = self.auth.summary(self.plan)
        with self.assertRaises(InitializationError):
            self.handle(request)
        self.assertEqual(self.auth.summary(self.plan), before)
        self.cold()

        replay, _, _ = self.call(28820, {"quest_id_list": [11103]})
        self.assertEqual(replay, {"result": 0})
        self.assertEqual(self.plan._settings_store.backend.receipt(receipt_key)["result"],
                         {"items": rewards})
        self.cold()
        self.assertEqual(self.projector().private_state_dto()["mains"][11103]["status"], 9)
        self.assertEqual(verify_reconstruction(self.plan._settings_store.backend)["commits"] > 0, True)

    def test_position_task_completion_and_fault_rollback(self):
        position = {
            "stage_id": data.MAP_ID, "map_status": 0,
            "position_x": 1.25, "position_y": -2.5, "position_z": 3.75,
            "rotation_x": 0.0, "rotation_y": 0.0, "rotation_z": 0.0, "rotation_w": 1.0,
        }
        response, _, _ = self.call(79602, {
            "activity_id": data.ACTIVITY_ID, "stage_list": [position],
        })
        self.assertEqual(response, {"result": 0})

        task_id = 11101001
        response, _, _ = self.call(28832, {"param": task_id, "value": 1})
        self.assertEqual(response, {"result": 0})
        response, _, request = self.call(28822, {"quest_task_id": [task_id]})
        self.assertEqual(response, {"result": 0})
        before = self.auth.summary(self.plan)
        with self.assertRaises(InitializationError):
            self.handle(request)
        self.assertEqual(self.auth.summary(self.plan), before)
        self.cold()
        response, _, _ = self.call(28822, {"quest_task_id": [task_id]})
        self.assertEqual(response, {"result": 0})

        committed = self.auth.summary(self.plan)
        store = self.plan._settings_store.backend
        with patch.object(store, "commit", side_effect=StoreError("sqlite-save-transaction-failed")) as commit:
            with self.assertRaises(InitializationError):
                changed_position = dict(position, position_x=8.5)
                self.call(79602, {"activity_id": data.ACTIVITY_ID,
                                  "stage_list": [changed_position]})
            self.assertTrue(commit.called)
        self.assertEqual(self.auth.summary(self.plan), committed)
        self.cold()
        state = self.projector().private_state_dto()
        self.assertEqual(state["position"], position)
        self.assertEqual(state["tasks"][task_id]["status"], 1)
        self.assertEqual(state["tasks"][task_id]["progress"], 1)

    def test_silent_unlock_sql_fault_does_not_advance_or_partially_commit(self):
        self.game.close()
        self.plan.close()
        self.seed_legacy_completed_main()
        self.plan, self.session = self.make_plan("save.sqlite3")
        self.open()
        sys_id = next(iter(data.FUNCTIONS))
        values = adapter._seed_values(self.plan)
        seeded = mode.Projector(values).current(values, user_level=adapter._user_level(values))
        self.assertEqual(seeded["functions"], [])
        condition = data.CONDITIONS[data.FUNCTIONS[sys_id]["condition_id"]]
        self.assertTrue(all(seeded["tasks"][task_id]["status"] == 1
                            for task_id in condition["params"]))
        before = self.auth.summary(self.plan)
        sequence = (self.game._last_request_index, self.game._last_ack,
                    self.game._highest_server_index, self.game._next_server_index)
        store = self.plan._settings_store.backend
        with patch.object(store, "commit", side_effect=StoreError("sqlite-save-transaction-failed")) as commit:
            with self.assertRaises(InitializationError):
                self.call(28834, {"sys_id": sys_id})
            self.assertTrue(commit.called)
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertEqual((self.game._last_request_index, self.game._last_ack,
                          self.game._highest_server_index, self.game._next_server_index), sequence)
        self.cold()
        response, frames, _ = self.call(28834, {"sys_id": sys_id})
        self.assertIsNone(response)
        self.assertEqual(frames, ())
        self.assertEqual(self.projector().private_state_dto()["functions"], [sys_id])

    def test_sea_battle_first_clear_receipt_cached_retry_and_real_replay(self):
        self.game.close()
        self.plan.close()
        self.seed_legacy_sea_task()
        self.plan, self.session = self.make_plan("save.sqlite3")
        self.open()

        from v5_server.business.h08_seizure_battle import _account_state

        def battle_request():
            settings = self.plan._settings_store.snapshot()
            values = _account_state(self.plan, settings, self.plan._now())[0]
            hero_id = next(row["hero_base_info"]["id"] for row in values[14009]["hero_info_list"]
                           if row.get("unlock") == 1)
            return {"common_info": {
                "type": 84, "dest": 400101, "activity_id": data.CHILD_ACTIVITY_ID,
                "battle_times": 1, "cooperate_unique_skill_id": 0,
                "cooperate_unique_skill_level": 0,
                "hero_list": [{"hero_id": hero_id, "hero_type": 1,
                               "owner_id": self.game._base._broker._config.user_id}],
                "mimir_info": [{"mimir_id": 0, "chip_list": [], "hero_id": 0,
                                "hero_chip_list": []}],
            }, "is_restarted_battle": 0}, hero_id

        def win_battle(hero_id, peer):
            session = self.plan._battle_sessions.current()
            self.assertIsNotNone(session)
            self.assertEqual(session.hero_ids, (hero_id,))
            self.plan._battle_sessions.ready(
                peer, session.player_id, session.battle_id,
            )
            self.plan._battle_sessions.accept_report(peer, ModeReport(
                session.battle_id, session.player_id, 1, 65_000, (1,), (1,),
            ))
            response, frames, request = self.call(54032, {"battle_id": session.battle_id})
            self.assertEqual(response["result"], 0)
            return session, response["battle_result"], frames, request

        entry, entry_frame, _ = self.call(54030, battle_request()[0])
        self.assertEqual(entry, {"result": 0})
        hero_id = battle_request()[1]
        entry_commands = [frame.command for frame in entry_frame]
        self.assertEqual(entry_commands, [54031, 54003, 54007])
        first_session, first_result, settle_frames, _ = win_battle(hero_id, ("qz", 1))
        self.assertEqual(settle_frames[-1].command, 54033)
        first_rewards = [{"id": item, "num": amount}
                         for item, amount in engine._sea_rewards(400101)]
        self.assertEqual(first_result["all_drop_list"], [{
            "battle_times": 1, "gain_list": first_rewards,
        }])
        self.assertEqual(self.projector().private_state_dto()["sea_completed"], [400101])
        self.assertEqual(self.projector().private_state_dto()["tasks"][11103901]["progress"], 1)
        store = self.plan._settings_store.backend
        receipt_key = canonical([
            "quanzhou-sea-first-v1", store.save_id, 400101,
        ]).decode("ascii")
        self.assertEqual(store.receipt(receipt_key)["result"], {"items": first_rewards})
        first_balances = dict(self.plan._sqlite_runtime.role_state["balances"])

        retry, retry_frames, _ = self.call(54032, {"battle_id": first_session.battle_id})
        self.assertEqual(retry["result"], 0)
        self.assertEqual(retry["battle_result"].get("all_drop_list", []), [])
        self.assertEqual(self.plan._settings_store.backend.receipt(receipt_key)["result"],
                         {"items": first_rewards})
        self.assertEqual(dict(self.plan._sqlite_runtime.role_state["balances"]), first_balances)

        self.battle_id_start = first_session.battle_id + 1
        self.cold()
        self.assertEqual(self.projector().private_state_dto()["sea_completed"], [400101])
        second_request, second_hero = battle_request()
        entry, _, _ = self.call(54030, second_request)
        self.assertEqual(entry, {"result": 0})
        second_session, second_result, second_frames, second_settle_request = win_battle(second_hero, ("qz", 2))
        self.assertEqual(second_frames[-1].command, 54033)
        self.assertNotEqual(second_session.battle_id, first_session.battle_id)
        self.assertEqual(second_result.get("all_drop_list", []), [])
        self.assertEqual(dict(self.plan._sqlite_runtime.role_state["balances"]), first_balances)
        self.assertEqual(self.plan._settings_store.backend.receipt(receipt_key)["result"],
                         {"items": first_rewards})
        before_transport_retry = self.auth.summary(self.plan)
        with self.assertRaises(InitializationError):
            self.handle(second_settle_request)
        self.assertEqual(self.auth.summary(self.plan), before_transport_retry)
