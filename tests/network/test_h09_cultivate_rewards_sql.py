"""Cultivation activity eligibility, task rewards and cold daily receipts."""
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from v5_server.business import h09_cultivate_adapter, h09_cultivate_hero


class CultivateRewardTests(unittest.TestCase):
    mode = h09_cultivate_hero
    adapter = h09_cultivate_adapter

    def test_compatibility_activity_is_v13_only_and_bounded(self):
        source = {"activity_list": [
            {"activity_id": 2, "start_time": 0, "stop_time": 0, "state": 1,
             "theme": 7, "template": 3, "sub_activity_id_list": [55]},
        ]}
        t0 = self.mode.COMPAT_START
        old = self.mode.activity_overlay(source, fresh_v13=False, now=t0 + 1)
        self.assertEqual(old, source)
        opened = self.mode.activity_overlay(source, fresh_v13=True, now=t0 + 1)
        self.assertEqual(opened["activity_list"][0], source["activity_list"][0])
        self.assertEqual(opened["activity_list"][1]["activity_id"], self.mode.ACTIVITY_ID)
        self.assertEqual(self.mode.visible_activity_ids(opened, t0 + 1), {self.mode.ACTIVITY_ID})
        self.assertEqual(self.mode.visible_activity_ids(opened, self.mode.COMPAT_STOP), set())

    def test_native_activity_window_wins_and_rotation_boundaries_are_contiguous(self):
        now = self.mode.COMPAT_START + 7 * 86400
        native = {"activity_list": [
            {"activity_id": 2, "start_time": 0, "stop_time": 0, "state": 1},
            {"activity_id": self.mode.ACTIVITY_ID, "start_time": now - 120,
             "stop_time": now + 7200, "state": 1, "theme": 9, "template": 3,
             "sub_activity_id_list": [77]},
        ]}
        projected = self.mode.activity_overlay(
            native, fresh_v13=True, supported_sqlite=True, now=now)
        self.assertEqual(projected, native)
        native_window = (now - 120, now + 7200)
        self.assertEqual(self.mode._active_window(projected, now), native_window)
        transaction = self.mode.make_transaction(
            64078, {"activity_id": self.mode.ACTIVITY_ID, "task_id_list": [431890101]},
            now, activity_window=native_window)
        self.assertEqual(transaction["request"]["activity_stop_time"], native_window[1])

        self.assertIsNone(self.mode.rotation_window(self.mode.COMPAT_START - 1))
        self.assertEqual(self.mode.rotation_window(self.mode.COMPAT_START),
                         (self.mode.COMPAT_START, self.mode.COMPAT_STOP))
        second = self.mode.rotation_window(self.mode.COMPAT_STOP)
        self.assertEqual(second, (self.mode.COMPAT_STOP,
                                  self.mode.COMPAT_STOP + self.mode.ROTATION_SECONDS))
        rotated = self.mode.activity_overlay(
            {"activity_list": []}, fresh_v13=False, supported_sqlite=True,
            now=self.mode.COMPAT_STOP)
        self.assertEqual(self.mode._active_window(rotated, self.mode.COMPAT_STOP), second)

    def test_low_revision_sqlite_fallback_sends_native_login_notification(self):
        from types import SimpleNamespace

        now = self.mode.COMPAT_STOP + 10
        source = {"activity_list": []}
        projector = self.mode.Projector({})
        plan = SimpleNamespace(
            _sqlite_runtime=SimpleNamespace(role_state={
                "gear_projectors": {self.mode.REPLAY_KEY: projector},
            }),
            _role_transactions_enabled=True,
            # Revision is ledger history, not a SQLite-format capability flag.
            _settings_store=SimpleNamespace(snapshot=lambda: {"revision": 17}),
            _seed={},
            _items=((11001, None, None), (14009, None, None)),
            _provider_values=lambda _now: (source, {"hero_info_list": []}),
        )
        with patch.object(self.adapter, "is_v13", return_value=False):
            self.assertTrue(self.adapter.available(plan))
            projected = self.adapter.activity_overlay(plan, source, now)
            self.assertEqual(self.mode._active_window(projected, now),
                             self.mode.rotation_window(now))
            notification = self.adapter.login_notification(plan, now)
            # A captured login may carry older batches before the authoritative one.
            plan._items = plan._items + plan._items
            batches = ({"activity_list": [{"activity_id": 1}]}, {"hero_info_list": []},
                       projected, {"hero_info_list": []})
            with patch.object(plan, "_provider_values", side_effect=AssertionError("reprojected")):
                self.assertEqual(self.adapter.login_notification(plan, now, projected=batches), notification)
        self.assertEqual(notification[0:2], (64077, "p64_pb.sc_64077"))
        self.assertEqual(notification[2]["activity_id"], self.mode.ACTIVITY_ID)

    def test_authenticated_low_revision_sqlite_projects_activity_but_cannot_claim_unready_task(self):
        from tests.network.test_h09_rogueteam_outside_sql import RogueTeamOutsideSqlTests
        fixture = RogueTeamOutsideSqlTests(
            "test_init_projects_native_activity_tree_and_same_day_login_is_idempotent")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        values = {item[0]: value for item, value in zip(
            fixture.plan._items, fixture.plan._provider_values(fixture.auth.NOW), strict=True)}
        self.assertIn(self.mode.ACTIVITY_ID, self.mode.visible_activity_ids(
            values[11001], fixture.auth.NOW))
        self.assertIsNotNone(self.adapter.login_notification(fixture.plan, fixture.auth.NOW))
        prior_transactions = len(fixture.plan._settings_store.snapshot()["role_transactions"])
        response, frames, _ = fixture.call(64078, {
            "activity_id": self.mode.ACTIVITY_ID, "task_id_list": [431890101],
        })
        self.assertEqual(response["result"], 2)
        self.assertEqual([frame.command for frame in frames], [64079])
        self.assertEqual(len(fixture.plan._settings_store.snapshot()["role_transactions"]), prior_transactions)
        fixture.cold()
        cold_values = {item[0]: value for item, value in zip(
            fixture.plan._items, fixture.plan._provider_values(fixture.auth.NOW), strict=True)}
        self.assertIn(self.mode.ACTIVITY_ID, self.mode.visible_activity_ids(
            cold_values[11001], fixture.auth.NOW))

    def test_v13_real_auth_login_emits_native_64077_after_11001(self):
        from tests.network.test_h09_rogueteam_outside_sql import RogueTeamOutsideSqlTests
        from v5_server.business import h07_account_snapshot as fresh

        source_builder = fresh._build_fresh_save

        def build_v13(preset, session_hash, nickname, skip_prologue, schema_raw, *, now=None):
            return source_builder(preset, session_hash, nickname, skip_prologue,
                                  schema_raw, policy=fresh.FRESH_POLICY_V13, now=now)

        fixture = RogueTeamOutsideSqlTests(
            "test_init_projects_native_activity_tree_and_same_day_login_is_idempotent")
        with patch.object(fresh, "FRESH_POLICY", fresh.FRESH_POLICY_V13), \
             patch.object(fresh, "FRESH_PRESET", fresh.FRESH_PRESET_V10), \
             patch.object(fresh, "build_fresh_save", build_v13):
            fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        commands = [frame.command for frame in fixture.init_frames]
        self.assertIn(64077, commands)
        self.assertLess(commands.index(11001), commands.index(64077))
        self.assertLess(commands.index(64077), commands.index(10201))
        frame = next(row for row in fixture.init_frames if row.command == 64077)
        payload = fixture.plan._codec.decode("p64_pb.sc_64077", frame.body)
        self.assertEqual(payload["activity_id"], self.mode.ACTIVITY_ID)
        self.assertEqual(len(payload["task_info_list"]), len(self.mode.TASKS))
        self.assertTrue(all(row["progress"] == 0 for row in payload["task_info_list"]))
        fixture.cold()
        cold_commands = [frame.command for frame in fixture.init_frames]
        self.assertIn(64077, cold_commands)
        self.assertLess(cold_commands.index(11001), cold_commands.index(64077))
        self.assertLess(cold_commands.index(64077), cold_commands.index(10201))

    def test_v13_compatibility_activity_expires_and_cli_claim_is_rejected(self):
        from tests.network.test_h09_rogueteam_outside_sql import RogueTeamOutsideSqlTests
        from v5_server.business import h07_account_snapshot as fresh

        source_builder = fresh._build_fresh_save

        def build_v13(preset, session_hash, nickname, skip_prologue, schema_raw, *, now=None):
            return source_builder(preset, session_hash, nickname, skip_prologue,
                                  schema_raw, policy=fresh.FRESH_POLICY_V13, now=now)

        fixture = RogueTeamOutsideSqlTests(
            "test_init_projects_native_activity_tree_and_same_day_login_is_idempotent")
        with patch.object(fresh, "FRESH_POLICY", fresh.FRESH_POLICY_V13), \
             patch.object(fresh, "FRESH_PRESET", fresh.FRESH_PRESET_V10), \
             patch.object(fresh, "build_fresh_save", build_v13):
            fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.auth.NOW = self.mode.COMPAT_STOP
        fixture.plan._clock = lambda: fixture.auth.NOW
        prior_cultivate = sum(row["kind"] in self.mode.TRANSACTION_KINDS
                              for row in fixture.plan._settings_store.snapshot()["role_transactions"])
        response, frames, _ = fixture.call(64078, {
            "activity_id": self.mode.ACTIVITY_ID, "task_id_list": [431890101],
        })
        self.assertEqual(response["result"], 2)
        self.assertIn(64079, [frame.command for frame in frames])
        self.assertEqual(sum(row["kind"] in self.mode.TRANSACTION_KINDS
                             for row in fixture.plan._settings_store.snapshot()["role_transactions"]),
                         prior_cultivate)
        next_period = self.adapter.login_notification(fixture.plan, self.mode.COMPAT_STOP)
        self.assertIsNotNone(next_period)
        self.assertEqual(next_period[2]["activity_id"], self.mode.ACTIVITY_ID)
        self.assertEqual(self.mode.rotation_window(self.mode.COMPAT_STOP),
                         (self.mode.COMPAT_STOP,
                          self.mode.COMPAT_STOP + self.mode.ROTATION_SECONDS))
        self.assertEqual(self.mode._day5(self.mode.COMPAT_STOP - 1),
                         self.mode._day5(self.mode.COMPAT_STOP))
        logical_day = self.mode._day5(self.mode.COMPAT_STOP - 1)
        self.assertEqual(self.mode._daily_claim_key(
            self.mode.COMPAT_START, logical_day),
            self.mode._daily_claim_key(self.mode.COMPAT_STOP, logical_day))

    def test_authenticated_daily_claim_uses_projected_point_total(self):
        from tests.network.test_h09_rogueteam_outside_sql import RogueTeamOutsideSqlTests
        fixture = RogueTeamOutsideSqlTests(
            "test_init_projects_native_activity_tree_and_same_day_login_is_idempotent")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        provider_rows = []
        for row in fixture.plan._provider_records:
            item = dict(row)
            if row["command"] == 11001:
                item["values"] = self.mode.activity_overlay(
                    row["values"], fresh_v13=True, now=fixture.auth.NOW)
            provider_rows.append(item)
        fixture.plan._provider_records = tuple(provider_rows)
        before = fixture.plan._settings_store.snapshot()
        response, frames, _ = fixture.call(64084, {"activity_id": self.mode.ACTIVITY_ID})
        self.assertEqual(response["result"], 2)
        self.assertEqual([frame.command for frame in frames], [64085])
        after = fixture.plan._settings_store.snapshot()
        self.assertEqual(len(after["role_transactions"]), len(before["role_transactions"]))
        task_owner = fixture.plan._sqlite_runtime.role_state.get("task_projector")
        self.assertLess(task_owner.point1["active_point"], 100)

    def test_progress_uses_only_unlocked_native_hero_facts(self):
        from tests.network.test_h09_rogueteam_outside_sql import RogueTeamOutsideSqlTests
        from v5_server.business.h07_gear_rpc import _seed_values
        fixture = RogueTeamOutsideSqlTests(
            "test_init_projects_native_activity_tree_and_same_day_login_is_idempotent")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        own = _seed_values(fixture.plan)[14009]
        progress = self.mode.hero_progress(own)
        source_ids = {row["hero_base_info"]["id"] for row in own["hero_info_list"]
                      if row.get("unlock") == 1}
        targets = {task["hero"] for task in self.mode.TASKS.values()}
        self.assertFalse(source_ids & targets)
        self.assertTrue(progress)
        self.assertTrue(all(value == 0 for value in progress.values()))
        opened = self.mode.activity_overlay(
            _seed_values(fixture.plan)[11001], fresh_v13=True,
            now=self.mode.COMPAT_START + 1)
        payload = self.mode.Projector(_seed_values(fixture.plan)).login_payload(
            own, opened, self.mode.COMPAT_START + 1)
        self.assertEqual(payload["activity_id"], self.mode.ACTIVITY_ID)
        self.assertEqual(len(payload["task_info_list"]), len(self.mode.TASKS))
        self.assertTrue(all(row["progress"] == progress[row["id"]]
                            for row in payload["task_info_list"]))

    def test_daily_point_witness_is_server_created_and_replay_validated(self):
        now = self.mode.COMPAT_START + 1
        tx = self.mode.make_transaction(
            64084, {"activity_id": self.mode.ACTIVITY_ID}, now,
            "2026-11-25", 100)
        self.mode.validate_transaction(tx)
        self.assertEqual(tx["request"]["active_point"], 100)
        invalid = {**tx, "request": {**tx["request"], "active_point": "100"}}
        with self.assertRaises(ValueError):
            self.mode.validate_transaction(invalid)

    def test_v13_sqlite_positive_task_daily_claim_retry_and_cold_recovery(self):
        from datetime import datetime, timezone
        from itertools import count
        from types import SimpleNamespace
        import json
        import uuid
        from unittest.mock import patch
        from tests.network.test_h09_fresh_core_sql import (
            _core_factory_namespace, _resource_common, _resource_state,
        )
        from tests.network.test_h09_newbie_v3_sql import _ModernSqlFixture, _report_body, _varint
        from v5_server.business import h07_account_snapshot as account
        from v5_server.business import h07_task_rewards as task_rules
        from v5_server.business import h08_gm
        from v5_server.business.h08_battle_session import BattleSessions
        from v5_server.business.h09_sqlite_store import StoreError
        from v5_server.business.h07_initialization import InitializationError
        from v5_server.network.battle_endpoint import BattleEndpoint
        from v5_server.network.battle_wire import AppFrame

        now = self.mode.COMPAT_STOP - 1
        temp = tempfile.TemporaryDirectory(prefix="cultivate-sql-")
        self.addCleanup(temp.cleanup)
        output = Path(temp.name) / "account"
        output.mkdir()
        namespace = _core_factory_namespace(output, now, seizure_enabled=True)
        previous_auth_now = namespace["previous_auth_now"]
        self.addCleanup(setattr, namespace["auth"], "NOW", previous_auth_now)
        fixture = _ModernSqlFixture(namespace, skip=True)
        self.addCleanup(fixture.close)
        frames = fixture.open()
        self.assertIs(account.configured_fresh_policy(fixture.plan._seed), account.FRESH_POLICY_V13)
        self.assertIn(64077, [frame.command for frame in frames])

        user_id = fixture.game._base._broker._config.user_id
        fixture.plan._gm_user_id = user_id
        settings = fixture.plan._settings_store.snapshot()
        mail = h08_gm.prepare_send(fixture.plan, {
            "expectedRevision": settings["revision"],
            "operationId": str(uuid.uuid4()),
            "payload": {
                "kind": "mail", "title": "Cultivate Hero QA",
                "sender": "GM", "body": "Disposable V13 acceptance materials",
                "expiryDays": 30,
                "attachments": [
                    {"id": 1, "num": 1000}, {"id": 2, "num": 10000},
                    {"id": 38, "num": 1400}, {"id": 20003, "num": 20},
                    {"id": 40103, "num": 30}, {"id": 40411, "num": 24},
                    {"id": 40412, "num": 12}, {"id": 40413, "num": 3},
                ],
            },
        })
        mail_receipt = h08_gm.commit_send(fixture.plan, mail)
        self.assertEqual(mail_receipt["delivery"], "next-login")
        fixture.cold()
        mail_claim, _, _ = fixture.call(30004, {"id": mail_receipt["id"]})
        self.assertEqual(mail_claim["result"], 0)

        own = fixture.plan._sqlite_runtime.role_state["own"]
        before_hero = next((row for row in own["hero_info_list"]
                            if row["hero_base_info"]["id"] == 1166), None)
        self.assertTrue(before_hero is None or before_hero.get("unlock") != 1)
        selected, _, _ = fixture.call(16016, {"id": 5030301, "up": 1166})
        self.assertEqual(selected["result"], 0)
        draw_count = 0
        for _ in range(14):
            draw, _, _ = fixture.call(16010, {
                "type": 10, "pool": 5030301, "cost": {"id": 38, "num": 10},
            })
            self.assertEqual(draw["result"], 0)
            draw_count += 10
            own = fixture.plan._sqlite_runtime.role_state["own"]
            owned = next((row for row in own["hero_info_list"]
                          if row["hero_base_info"]["id"] == 1166 and row.get("unlock") == 1), None)
            if owned is not None:
                break
        self.assertIsNotNone(owned, "the selected 70-pull banner must guarantee the second S as UP")

        purchased, _, _ = fixture.call(15016, {"num": 0})
        self.assertEqual(purchased["result"], 0)

        values, balances, _sources = _resource_state(fixture)
        common = _resource_common(values, user_id, 2010101)
        common["hero_list"][0]["hero_id"] = 1166
        battle_ids = count(2**40)
        sessions = BattleSessions(lambda owner: owner is fixture.game,
                                  id_factory=lambda: next(battle_ids))
        fixture.plan._battle_sessions = sessions
        fixture.plan._battle_udp_port = 32101
        endpoint = BattleEndpoint(sessions)
        entry, entry_frames, _ = fixture.call(54030, {
            "common_info": common, "is_restarted_battle": 0,
        })
        self.assertEqual(entry["result"], 0)
        self.assertEqual([row.command for row in entry_frames], [54031, 54003, 54007])
        session = sessions.current()
        peer_key = ("cultivate-sql-battle", session.battle_id)
        peer = SimpleNamespace(ready=False)
        ready_body = (_varint(8) + _varint(user_id)
                      + _varint(16) + _varint(session.battle_id))
        ready = endpoint._application(peer_key, peer, AppFrame(1, 130, ready_body, rpc_id=1))
        self.assertTrue(any(row.opcode == 125 for row in ready))
        accepted = endpoint._application(
            peer_key, peer, AppFrame(1, 132, _report_body(session), rpc_id=2),
        )
        self.assertTrue(any(row.opcode == 134 for row in accepted))
        self.assertTrue(any(row.opcode == 135 for row in accepted))
        settled, _, _ = fixture.call(54032, {"battle_id": session.battle_id})
        self.assertEqual(settled["result"], 0)
        self.assertEqual(settled["battle_result"]["result"], 1)

        potions_left = 20
        iterations = 0
        while fixture.plan._sqlite_runtime.role_state["task_projector"].user_level < 30:
            if iterations > 32:
                self.fail("real resource sweeps did not reach user level 30")
            values, balances, _sources = _resource_state(fixture)
            stamina = balances.get(4, 0)
            if stamina < 100:
                usable = min(potions_left, (999 - stamina) // 120)
                if usable < 1:
                    self.assertGreaterEqual(stamina, 10)
                else:
                    used, _, _ = fixture.call(17012, {
                        "use_item_list": [{"item_info": {"id": 20003, "num": usable}}],
                    })
                    self.assertEqual(used["result"], 0)
                    potions_left -= usable
                    values, balances, _sources = _resource_state(fixture)
                    stamina = balances.get(4, 0)
            count_now = min(10, stamina // 10)
            self.assertGreater(count_now, 0)
            sweep_common = _resource_common(values, user_id, 2010101)
            sweep_common["hero_list"][0]["hero_id"] = 1166
            sweep_common["battle_times"] = count_now
            swept, _, _ = fixture.call(54038, {
                "common_info": sweep_common, "chapter_id": 2011,
            })
            self.assertEqual(swept["result"], 0)
            self.assertEqual(swept["battle_result"]["clear_times"], count_now)
            iterations += 1

        role_task = fixture.plan._sqlite_runtime.role_state["task_projector"]
        self.assertGreaterEqual(role_task.user_level, 30)
        self.assertGreaterEqual(draw_count, 1)

        def grow(count_items):
            reply, _, _ = fixture.call(14014, {
                "id": 1166, "item_list": [{"id": 40103, "num": count_items}],
            })
            self.assertEqual(reply["result"], 0)

        grow(2)
        hero = next(row for row in fixture.plan._sqlite_runtime.role_state["own"]["hero_info_list"]
                    if row["hero_base_info"]["id"] == 1166)
        self.assertEqual(hero["hero_base_info"]["level"], 20)
        for _ in range(1):
            broken, _, _ = fixture.call(14036, {"hero_id": 1166})
            self.assertEqual(broken["result"], 0)
        grow(6)
        hero = next(row for row in fixture.plan._sqlite_runtime.role_state["own"]["hero_info_list"]
                    if row["hero_base_info"]["id"] == 1166)
        self.assertEqual(hero["hero_base_info"]["level"], 30)
        broken, _, _ = fixture.call(14036, {"hero_id": 1166})
        self.assertEqual(broken["result"], 0)
        grow(7)
        hero = next(row for row in fixture.plan._sqlite_runtime.role_state["own"]["hero_info_list"]
                    if row["hero_base_info"]["id"] == 1166)
        self.assertEqual(hero["hero_base_info"]["level"], 40)

        role_task = fixture.plan._sqlite_runtime.role_state["task_projector"]
        daily_ids = (6002, 6004, 6006, 6007, 6009, 6013)
        for task_id in daily_ids:
            rule = task_rules.TASK_RULES[task_id]
            row = role_task.tasks[task_id]
            self.assertGreaterEqual(row["progress"], rule[1], f"daily task {task_id}")
            claimed, _, _ = fixture.call(28010, {"id": task_id})
            self.assertEqual(claimed["result"], 0, f"daily task claim {task_id}")

        role_task = fixture.plan._sqlite_runtime.role_state["task_projector"]
        self.assertEqual(role_task.point1["active_point"], 100)
        request = {"activity_id": self.mode.ACTIVITY_ID,
                   "task_id_list": [431890101]}
        task_transaction_count = len(fixture.plan._settings_store.snapshot()["role_transactions"])
        store = fixture.plan._settings_store.backend
        with patch.object(store, "commit", side_effect=StoreError("cultivate-retry")):
            try:
                failed, _, _ = fixture.call(64078, request)
            except InitializationError as error:
                self.assertEqual(error.code, "cultivate-retry")
                failed = {"result": 2}
        self.assertEqual(failed["result"], 2)
        self.assertEqual(len(fixture.plan._settings_store.snapshot()["role_transactions"]),
                         task_transaction_count)
        fixture.cold()
        accepted_task, task_frames, _ = fixture.call(64078, request)
        self.assertEqual(accepted_task["result"], 0)
        self.assertEqual(task_frames[-1].command, 64079)
        task_owner = fixture.plan._sqlite_runtime.role_state["gear_projectors"][self.mode.REPLAY_KEY]
        self.assertIn(f"{self.mode.COMPAT_START}:431890101", task_owner._claimed)
        task_after_count = len(fixture.plan._settings_store.snapshot()["role_transactions"])
        duplicate_task, _, _ = fixture.call(64078, request)
        self.assertEqual(duplicate_task["result"], 2)
        self.assertEqual(len(fixture.plan._settings_store.snapshot()["role_transactions"]), task_after_count)

        daily, daily_frames, _ = fixture.call(64084, {"activity_id": self.mode.ACTIVITY_ID})
        self.assertEqual(daily["result"], 0)
        self.assertEqual(daily_frames[-1].command, 64085)
        daily_after_count = len(fixture.plan._settings_store.snapshot()["role_transactions"])
        duplicate_daily, _, _ = fixture.call(64084, {"activity_id": self.mode.ACTIVITY_ID})
        self.assertEqual(duplicate_daily["result"], 2)
        self.assertEqual(len(fixture.plan._settings_store.snapshot()["role_transactions"]), daily_after_count)

        receipts = fixture.plan._settings_store.backend._conn.execute(
            "SELECT family, receipt_key, input_sha256, result_payload FROM claim_receipts "
            "WHERE family IN ('cultivate_hero_task', 'cultivate_hero_daily') ORDER BY family, receipt_key"
        ).fetchall()
        self.assertEqual(len(receipts), 2)
        self.assertEqual({row[0] for row in receipts}, {"cultivate_hero_task", "cultivate_hero_daily"})
        settings = fixture.plan._settings_store.snapshot()
        role_rows = list(settings["role_transactions"])
        timed_grants = [row for row in role_rows if row.get("kind") == "timed_material_grant"
                        and any(item.get("id") == 54096 for item in row["request"]["rows"])]
        self.assertEqual(len(timed_grants), 2)
        self.assertTrue(all(row["request"]["rows"][0]["time_valid"] == self.mode.COMPAT_STOP
                            for row in timed_grants))
        self.assertTrue(all(row.get("kind") in self.mode.TRANSACTION_KINDS | {"timed_material_grant"}
                            for row in role_rows[-4:]))

        fixture.cold()
        cold_64077 = next(frame for frame in fixture.init_frames if frame.command == 64077)
        cold_state = fixture.plan._codec.decode("p64_pb.sc_64077", cold_64077.body)
        self.assertIn(431890101, cold_state["got_reward_task_id_list"])
        self.assertTrue(cold_state["daily_pt_task_got_flag"])
        cold_material_frame = next(frame for frame in fixture.init_frames if frame.command == 17009)
        cold_material = fixture.plan._codec.decode("p17_pb.sc_17009", cold_material_frame.body)
        self.assertTrue(any(row.get("id") == 54096 and row.get("num") == 15
                            and row.get("time_valid") == self.mode.COMPAT_STOP
                            for row in cold_material["material_list"]))
        cold_task_repeat, _, _ = fixture.call(64078, request)
        cold_daily_repeat, _, _ = fixture.call(64084, {"activity_id": self.mode.ACTIVITY_ID})
        self.assertEqual(cold_task_repeat["result"], 2)
        self.assertEqual(cold_daily_repeat["result"], 2)
        self.assertEqual(len(fixture.plan._settings_store.backend._conn.execute(
            "SELECT 1 FROM claim_receipts WHERE family IN ('cultivate_hero_task', 'cultivate_hero_daily')"
        ).fetchall()), 2)

        next_start, next_stop = self.mode.rotation_window(self.mode.COMPAT_STOP)
        fixture.auth.NOW = next_start
        fixture.plan._clock = lambda: fixture.auth.NOW
        period_values = {item[0]: value for item, value in zip(
            fixture.plan._items, fixture.plan._provider_values(next_start), strict=True)}
        self.assertEqual(self.mode._active_window(period_values[11001], next_start),
                         (next_start, next_stop))
        self.assertFalse(any(row.get("id") == 54096 and row.get("num", 0) > 0
                             and row.get("time_valid") == self.mode.COMPAT_STOP
                             for row in period_values[17009]["material_list"]))
        next_login = self.adapter.login_notification(fixture.plan, next_start)
        self.assertIsNotNone(next_login)
        self.assertNotIn(431890101, next_login[2].get("got_reward_task_id_list", []))
        self.assertTrue(next_login[2]["daily_pt_task_got_flag"])

        next_task, next_task_frames, _ = fixture.call(64078, request)
        self.assertEqual(next_task["result"], 0)
        self.assertEqual(next_task_frames[-1].command, 64079)

        same_logical_day_state = fixture.plan._settings_store.snapshot()
        same_day_daily, _, _ = fixture.call(
            64084, {"activity_id": self.mode.ACTIVITY_ID})
        self.assertEqual(same_day_daily["result"], 2)
        self.assertEqual(fixture.plan._settings_store.snapshot(), same_logical_day_state)

        second_logical_day = next_start + 86400
        fixture.auth.NOW = second_logical_day
        fixture.plan._clock = lambda: fixture.auth.NOW
        fixture.cold()
        second_day_login = next(frame for frame in fixture.init_frames if frame.command == 64077)
        second_day_payload = fixture.plan._codec.decode("p64_pb.sc_64077", second_day_login.body)
        self.assertIn(431890101, second_day_payload["got_reward_task_id_list"])
        self.assertFalse(second_day_payload["daily_pt_task_got_flag"])
        self.assertLess(
            fixture.plan._sqlite_runtime.role_state["task_projector"].point1["active_point"], 100)

        next_purchase, _, _ = fixture.call(15016, {"num": 0})
        self.assertEqual(next_purchase["result"], 0)
        for _ in range(3):
            values, balances, _sources = _resource_state(fixture)
            stamina = balances.get(4, 0)
            count_now = min(10, stamina // 10)
            self.assertGreater(count_now, 0)
            sweep_common = _resource_common(values, user_id, 2010101)
            sweep_common["hero_list"][0]["hero_id"] = 1166
            sweep_common["battle_times"] = count_now
            swept, _, _ = fixture.call(54038, {
                "common_info": sweep_common, "chapter_id": 2011,
            })
            self.assertEqual(swept["result"], 0)
        touched, _, _ = fixture.call(32054, {})
        self.assertEqual(touched["result"], 0)

        role_task = fixture.plan._sqlite_runtime.role_state["task_projector"]
        daily_ids = (6002, 6004, 6006, 6007, 6009, 6013)
        for task_id in daily_ids:
            rule = task_rules.TASK_RULES[task_id]
            row = role_task.tasks[task_id]
            self.assertGreaterEqual(row["progress"], rule[1], f"next-period daily task {task_id}")
            claimed, _, _ = fixture.call(28010, {"id": task_id})
            self.assertEqual(claimed["result"], 0, f"next-period daily task claim {task_id}")
            role_task = fixture.plan._sqlite_runtime.role_state["task_projector"]
        self.assertEqual(role_task.point1["active_point"], 100)
        next_daily, next_daily_frames, _ = fixture.call(
            64084, {"activity_id": self.mode.ACTIVITY_ID})
        self.assertEqual(next_daily["result"], 0)
        self.assertEqual(next_daily_frames[-1].command, 64085)

        fixture.cold()
        next_cold_64077 = next(frame for frame in fixture.init_frames if frame.command == 64077)
        next_cold_state = fixture.plan._codec.decode("p64_pb.sc_64077", next_cold_64077.body)
        self.assertIn(431890101, next_cold_state["got_reward_task_id_list"])
        self.assertTrue(next_cold_state["daily_pt_task_got_flag"])
        next_cold_material_frame = next(frame for frame in fixture.init_frames if frame.command == 17009)
        next_cold_material = fixture.plan._codec.decode(
            "p17_pb.sc_17009", next_cold_material_frame.body)
        self.assertTrue(any(row.get("id") == 54096 and row.get("num") == 15
                            and row.get("time_valid") == next_stop
                            for row in next_cold_material["material_list"]))
        repeated_next_task, _, _ = fixture.call(64078, request)
        repeated_next_daily, _, _ = fixture.call(
            64084, {"activity_id": self.mode.ACTIVITY_ID})
        self.assertEqual(repeated_next_task["result"], 2)
        self.assertEqual(repeated_next_daily["result"], 2)

        receipts = fixture.plan._settings_store.backend._conn.execute(
            "SELECT family, receipt_key FROM claim_receipts "
            "WHERE family IN ('cultivate_hero_task', 'cultivate_hero_daily') ORDER BY family, receipt_key"
        ).fetchall()
        self.assertEqual(len(receipts), 4)
        task_periods = {json.loads(key)[2] for family, key in receipts
                        if family == "cultivate_hero_task"}
        daily_periods = {json.loads(key)[2] for family, key in receipts
                         if family == "cultivate_hero_daily"}
        self.assertEqual(task_periods, {self.mode.COMPAT_START, next_start})
        self.assertEqual(daily_periods, {self.mode.COMPAT_START, next_start})


if __name__ == "__main__":
    unittest.main()
