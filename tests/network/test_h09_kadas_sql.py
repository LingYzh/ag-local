"""Kadas 84331/84332/84334 over the real offline SQLite role path."""
from copy import deepcopy
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h09_kadas_projector as mode
from v5_server.business import h09_kadas_task_rules as task_rules
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame, FramingError

from tests.network.test_h09_vehicle_ball_sql import sql_fixture_namespace

ACTIVITY = 4343601


class KadasSqlTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp_root = Path(temp.name)
        ns = sql_fixture_namespace()
        ns["OUT"] = self.temp_root
        self.fixture = ns
        self.auth = ns["auth"]
        self.addCleanup(setattr, self.auth, "NOW", self.auth.NOW)
        self.auth.NOW = ns["NOW"]
        self.task_rows = (60545, 60546)
        self.seed_provider = {
            "activity_id": ACTIVITY,
            "tank_id": 312,
            "mission_list": [436100, 436101],
            "tank_info": [{"tank_id": 312, "weapon_list": [103, 106, 201]}],
            "challenge_stage_info": {"round": 4, "max_score": 800},
        }
        self.path, _identity, self.inputs, self.config = ns["prepare"](True)
        self.game = None
        self.index = 0
        self.plan, self.session = self._make_plan()
        self.addCleanup(lambda: self.plan.close())
        self.open()
        self.fresh_login_provider = self._provider_from(self.login_frames)
        if self._testMethodName == 'test_new_account_full_route_and_resident_rewards':
            self.addCleanup(lambda: self.game.close())
            return
        self.game.close()
        self.plan.close()
        self.game = None
        self._prepare_provider_fixture(self.seed_provider, True, "kadas")
        self.plan, self.session = self._make_plan_with_provider(self.seed_provider)
        self.open()
        self.legacy_login_provider = self._provider_from(self.login_frames)

    def _prepare_provider_fixture(self, provider, skip, folder):
        output = self.temp_root / folder
        output.mkdir()
        self.fixture["OUT"] = output
        from v5_server.business.h07_account_snapshot import OwnAccountPlan
        original = OwnAccountPlan.configure_settings

        def configure(plan, config):
            self._install_seed_provider(plan, provider)
            return original(plan, config)

        with patch.object(OwnAccountPlan, "configure_settings", configure):
            self.path, _identity, self.inputs, self.config = self.fixture["prepare"](skip)

    def _make_plan(self):
        return self.auth.make_plan(self.inputs, self.config, self.path / "save.sqlite3")

    def _make_plan_with_provider(self, provider):
        from v5_server.business.h07_account_snapshot import OwnAccountPlan
        original = OwnAccountPlan.configure_settings

        def configure(plan, config):
            self._install_seed_provider(plan, provider)
            return original(plan, config)

        with patch.object(OwnAccountPlan, "configure_settings", configure):
            return self._make_plan()

    @staticmethod
    def _install_seed_provider(plan, provider):
        record = {"command": 84331, "message": "p84_pb.sc_84331",
                  "values": deepcopy(provider)}
        seed_records = list(plan._seed["records"])
        existing = next((i for i, row in enumerate(seed_records)
                         if row["command"] == 84331), None)
        if existing is None:
            position = next((i for i, row in enumerate(seed_records)
                             if row["command"] == 10201), len(seed_records))
            seed_records.insert(position, record)
        else:
            seed_records[existing] = record
        plan._seed["records"] = seed_records
        provider_records = list(plan._provider_records)
        existing = next((i for i, row in enumerate(provider_records)
                         if row["command"] == 84331), None)
        if existing is None:
            position = next((i for i, row in enumerate(provider_records)
                             if row["command"] == 10201), len(provider_records))
            provider_records.insert(position, record)
        else:
            provider_records[existing] = record
        plan._provider_records = tuple(provider_records)
        for records in (plan._seed["records"], list(plan._provider_records)):
            task_record = next(row for row in records if row["command"] == 28001)
            task_provider = deepcopy(task_record["values"])
            assignments = list(task_provider.get("assignment_list", []))
            present = {row.get("id") for row in assignments if type(row) is dict}
            for ident in (60545, 60546):
                if ident not in present:
                    assignments.append({"id": ident, "progress": 0,
                        "complete_flag": 0, "expired_timestamp": 0})
            task_provider["assignment_list"] = assignments
            task_record["values"] = task_provider
            if records is not plan._seed["records"]:
                provider_records = list(plan._provider_records)
                provider_task = next(row for row in provider_records if row["command"] == 28001)
                provider_task["values"] = task_provider
                plan._provider_records = tuple(provider_records)
        items = list(plan._items)
        item = (84331, "snapshot", "p84_pb.sc_84331")
        existing = next((i for i, row in enumerate(items) if row[0] == 84331), None)
        if existing is None:
            position = next((i for i, row in enumerate(items) if row[0] == 10201), len(items))
            items.insert(position, item)
        else:
            items[existing] = item
        plan._items = tuple(items)

    def _provider_from(self, frames):
        frame = next(frame for frame in frames if frame.command == 84331)
        return self.plan._codec.decode("p84_pb.sc_84331", frame.body)

    def open(self):
        self.plan._clock = lambda: self.auth.NOW
        self.game, self.broker = self.auth.authenticate(self.plan, self.session)
        self.index = 0
        self.login_frames = self.handle(ClientFrame(10200, 0, 0, b"", 8))
        self.game.responses_sent(self.login_frames)

    def handle(self, frame):
        with self.auth.forbid_scan()[0], self.auth.forbid_scan()[1]:
            return self.game.handle(frame)

    def call(self, command, request):
        self.index += 1
        package = command // 1000
        body = self.plan._codec.encode(f"p{package}_pb.cs_{command}", request)
        frame = ClientFrame(command, self.index, self.game._highest_server_index, body, 8)
        frames = self.handle(frame)
        self.game.responses_sent(frames)
        response = next(item for item in frames if item.command == command + 1)
        return (self.plan._codec.decode(f"p{package}_pb.sc_{command + 1}", response.body),
                frames, frame)

    def current(self):
        return self.plan._sqlite_runtime.role_state["gear_projectors"][mode.REPLAY_KEY]

    def _task(self, ident):
        return self.plan._sqlite_runtime.task_state["projector"].tasks[ident]

    def _summary(self):
        return self.auth.summary(self.plan)

    def reconnect(self):
        if self.game is not None:
            self.game.close()
        self.open()

    def cold(self):
        self.game.close()
        self.plan.close()
        self.plan, self.session = self._make_plan_with_provider(self.seed_provider)
        self.open()

    def test_new_account_full_route_and_resident_rewards(self):
        from v5_server.business import h09_kadas_race as race
        def login_value(command):
            frame = next(f for f in self.login_frames if f.command == command)
            return self.plan._codec.decode(f'p{command//1000}_pb.sc_{command}', frame.body)

        def balances():
            return {r['id']:r['num'] for command, field in ((15009,'currency_list'), (17009,'material_list'))
                    for r in login_value(command).get(field, [])}

        resident = {i for i, row in task_rules.TASKS.items() if row["activity_id"] == ACTIVITY}
        before = balances()
        gains = Counter()
        first_receipts = self._summary()['receipts']
        self.assertEqual(len(resident), 12)
        activity = next(f for f in self.login_frames if f.command == 11001)
        rows = self.plan._codec.decode('p11_pb.sc_11001', activity.body)['activity_list']
        self.assertEqual({r['activity_id']: r['template'] for r in rows
                          if r['activity_id'] in (ACTIVITY, 4343701)}, {ACTIVITY: 436, 4343701: 437})
        self.assertTrue(all(self._task(i)['complete_flag'] == 0 for i in resident))
        for i in sorted(race.STAGES):
            request = dict(activity_id=ACTIVITY, stage_id=i, result=0, round=1, score=100, kill_num=1)
            reply, _, _ = self.call(84332, request)
            self.assertEqual(reply['result'], 0, i)
        state = self.current().private_state_dto()
        self.assertEqual(set(state['mission_list']), set(race.STAGES))
        for i in sorted(resident):
            self.assertEqual(self._task(i)['progress'], task_rules.TASKS[i]['need'], i)
            claim = self.call(28010, {'id':i})[0]
            self.assertEqual(claim['result'], 0, i)
            self.assertCountEqual([(r['id'],r['num']) for r in claim['reward_list']],
                                  [tuple(pair) for pair in task_rules.TASKS[i]['reward']])
            for item, count in task_rules.TASKS[i]['reward']:
                gains[item] += count
        self.assertEqual(self._summary()['receipts']-first_receipts, len(resident))
        self.game.close()
        self.plan.close()
        self.plan, self.session = self._make_plan()
        self.open()
        self.assertEqual(self.current().private_state_dto(), state)
        after = balances()
        for item, count in gains.items():
            if item != 7031:
                self.assertEqual(after.get(item, 0) - before.get(item, 0), count, item)
        self.assertEqual([r['id'] for r in login_value(32009)['tag_info_list']].count(7031), 1)
        baseline = self._summary()
        for i in sorted(resident):
            self.assertEqual(self._task(i)['complete_flag'], 1, i)
            repeat = self.call(28010, {'id':i})[0]
            self.assertEqual(repeat['result'], 0, i)
            self.assertEqual(repeat.get('reward_list', []), [], i)
        self.assertEqual(self._summary(), baseline)

    def test_login_emits_fresh_provider_and_preserves_old_omissions(self):
        from v5_server.business.h08_item_grants import task_provider_rewards
        self.assertEqual({ident: task_provider_rewards(ident) for ident in (
            50202002, 50202003, 50202004, 50202005, 50202112,
        )}, {
            50202002: [{"id": 8020, "num": 1}],
            50202003: [{"id": 2200115, "num": 1}],
            50202004: [{"id": 2950, "num": 1}],
            50202005: [{"id": 9022, "num": 1}],
            50202112: [{"id": 7031, "num": 1}],
        })
        self.assertEqual(self.fresh_login_provider, {
            "activity_id": ACTIVITY,
            "tank_id": 312,
            "tank_info": [{"tank_id": 312, "weapon_list": [106]}],
            "challenge_stage_info": {"round": 0, "max_score": -1},
        })
        self.assertEqual(self.legacy_login_provider, self.seed_provider)
        omitted = {"activity_id": ACTIVITY, "tank_id": 312,
                   "challenge_stage_info": {"round": 7, "max_score": 250}}
        self.game.close()
        self.plan.close()
        self.game = None
        self._prepare_provider_fixture(omitted, False, "omitted")
        self.plan, self.session = self._make_plan_with_provider(omitted)
        self.open()
        provider = self._provider_from(self.login_frames)
        self.assertNotIn("mission_list", provider)
        self.assertNotIn("tank_info", provider)
        self.assertEqual(provider["challenge_stage_info"], {"round": 7, "max_score": 250})
        self.assertEqual(provider["activity_id"], ACTIVITY)
        self.assertEqual(provider["tank_id"], 312)

    def test_selection_settlement_task_reward_replay_and_cold_state(self):
        reply, frames, _ = self.call(84334, {
            "activity_id": ACTIVITY, "tank_id": 311, "weapon_list": [103, 106, 204],
        })
        self.assertEqual(reply["result"], 2)  # body 311 unlocks only after stage 436102
        self.assertEqual(self.call(84334, {
            "activity_id": ACTIVITY, "tank_id": 312, "weapon_list": [106],
        })[0]["result"], 0)
        self.assertEqual([frame.command for frame in self.call(84334, {
            "activity_id": ACTIVITY, "tank_id": 312, "weapon_list": [106],
        })[1]], [84335])

        reply, frames, report = self.call(84332, {
            "activity_id": ACTIVITY, "stage_id": 436102, "result": 0,
        })
        self.assertEqual(reply["result"], 0)
        commands = [frame.command for frame in frames]
        self.assertIn(28007, commands)
        self.assertEqual(commands, [28007, 84333, 84331])
        ack = self.plan._codec.decode("p84_pb.sc_84333",
            next(frame.body for frame in frames if frame.command == 84333))
        self.assertEqual(ack, {"result": 0})
        provider = self.plan._codec.decode("p84_pb.sc_84331",
            next(frame.body for frame in frames if frame.command == 84331))
        self.assertEqual(provider["mission_list"], [436100, 436101, 436102])
        self.assertEqual(provider["tank_id"], 312)
        self.assertEqual(self._task(60546)["progress"], 1)
        self.assertEqual(self.current()._state["report_sequence"], 1)
        transaction = self.plan._settings_store.snapshot()["role_transactions"][-1]
        self.assertEqual(transaction["kind"], "kadas_race_v1")
        self.assertEqual(transaction["request"]["intent"]["round"], 0)
        self.assertEqual(transaction["request"]["intent"]["score"], 0)
        self.assertEqual(transaction["request"]["intent"]["kill_num"], 0)

        claim_before = self._summary()
        task_before_claim = deepcopy(self._task(60546))
        receipts_before_claim = self.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,result_payload FROM claim_receipts "
            "WHERE family='task_reward_permanent' ORDER BY receipt_key").fetchall()
        with patch.object(self.plan._settings_store.backend, "commit",
                side_effect=StoreError("injected-kadas-claim-sql-commit")):
            with self.assertRaises(InitializationError):
                self.call(28010, {"id": 60546})
        self.assertEqual(self._summary(), claim_before)
        self.assertEqual(self._task(60546), task_before_claim)
        self.assertEqual(self.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,result_payload FROM claim_receipts "
            "WHERE family='task_reward_permanent' ORDER BY receipt_key").fetchall(),
            receipts_before_claim)
        self.reconnect()

        claim, claim_frames, _ = self.call(28010, {"id": 60546})
        self.assertEqual(claim["result"], 0)
        self.assertEqual(claim["reward_list"], [{"id": 40603, "num": 100}])
        receipts = self.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,result_payload FROM claim_receipts "
            "WHERE family='task_reward_permanent' ORDER BY receipt_key").fetchall()
        self.assertEqual(len(receipts), 1)
        task_after_claim = deepcopy(self._task(60546))
        state = self.current().private_state_dto()
        self.cold()
        self.assertEqual(self.current().private_state_dto(), state)
        self.assertEqual(self._task(60546), task_after_claim)
        self.assertEqual(self.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,result_payload FROM claim_receipts "
            "WHERE family='task_reward_permanent' ORDER BY receipt_key").fetchall(), receipts)
        before = self._summary()
        duplicate_claim, _, _ = self.call(28010, {"id": 60546})
        self.assertEqual(duplicate_claim["result"], 0)
        self.assertEqual(duplicate_claim.get("reward_list", []), [])
        self.assertEqual(self._summary(), before)

        # A same payload with a new frame index is a new play because 84332 has no action ID.
        reply, repeated_frames, repeated = self.call(84332, {
            "activity_id": ACTIVITY, "stage_id": 436102, "result": 0,
        })
        self.assertEqual(reply["result"], 0)
        self.assertEqual(self.current()._state["report_sequence"], 2)
        before = self._summary()
        with self.assertRaises(InitializationError):
            self.handle(repeated)
        self.assertEqual(self._summary(), before)
        self.assertEqual(self.current()._state["report_sequence"], 2)
        self.reconnect()

        # Complete the six PC normal stages, then unlock and report the challenge.
        for stage in (436103, 436104, 436105, 436106, 436107):
            self.assertEqual(self.call(84332, {
                "activity_id": ACTIVITY, "stage_id": stage, "result": 0,
            })[0]["result"], 0)
        self.assertEqual(self.call(84334, {
            "activity_id": ACTIVITY, "tank_id": 311, "weapon_list": [103, 103, 204],
        })[0]["result"], 0)
        self.assertEqual(self.call(84332, {
            "activity_id": ACTIVITY, "stage_id": 436401, "result": 1,
            "round": 9, "score": 12000, "kill_num": 3,
        })[0]["result"], 0)
        state = self.current().private_state_dto()
        self.assertEqual(state["round"], 9)
        self.assertEqual(state["max_score"], 12000)
        self.assertEqual(state["points"], 12000)
        self.assertEqual(state["kills"]["103"], 3)  # duplicate mounts count the weapon once
        self.assertEqual(self.current()._state["report_sequence"], 8)
        self.cold()
        self.assertEqual(self.current().private_state_dto(), state)

    def test_failed_reply_and_sql_commit_roll_back_report_and_task_progress(self):
        self.assertEqual(self.call(84334, {
            "activity_id": ACTIVITY, "tank_id": 312, "weapon_list": [106],
        })[0]["result"], 0)
        encode = self.plan._codec.encode
        from v5_server.business import h07_account_snapshot as account
        encode_frame = account.encode_server_frame

        def fail_for_message(target):
            def call(message, payload):
                if message == target:
                    raise CodecError("injected-kadas-response-body")
                return encode(message, payload)
            return call

        failures = (
            patch.object(self.plan._codec, "encode",
                side_effect=fail_for_message("p84_pb.sc_84333")),
            patch.object(account, "encode_server_frame", side_effect=lambda frame:
                (_ for _ in ()).throw(FramingError("injected-kadas-response-frame"))
                if frame.command == 84333 else encode_frame(frame)),
            patch.object(self.plan._settings_store.backend, "commit",
                side_effect=StoreError("injected-kadas-sql-commit")),
        )
        for fault_index, failure in enumerate(failures):
            before = self._summary()
            task_before = deepcopy(self.plan._sqlite_runtime.task_state["projector"].tasks)
            state_before = deepcopy(self.current().private_state_dto())
            sequence = (self.game._last_request_index, self.game._last_ack,
                        self.game._highest_server_index, self.game._next_server_index)
            if fault_index < 2:
                with failure, self.assertRaises((InitializationError, CodecError, FramingError, StoreError)):
                    self.call(84332, {
                        "activity_id": ACTIVITY, "stage_id": 436102, "result": 0,
                    })
            else:
                with failure:
                    rejected, _frames, _request = self.call(84332, {
                        "activity_id": ACTIVITY, "stage_id": 436102, "result": 0,
                    })
                self.assertEqual(rejected["result"], 2)
            self.assertEqual(self._summary(), before)
            self.assertEqual(self.plan._sqlite_runtime.task_state["projector"].tasks, task_before)
            self.assertEqual(self.current().private_state_dto(), state_before)
            if fault_index < 2:
                self.assertEqual((self.game._last_request_index, self.game._last_ack,
                                  self.game._highest_server_index, self.game._next_server_index), sequence)
            else:
                self.assertGreater(self.game._last_request_index, sequence[0])
            self.reconnect()

        reply, frames, _ = self.call(84332, {
            "activity_id": ACTIVITY, "stage_id": 436102, "result": 0,
        })
        self.assertEqual(reply["result"], 0)
        self.assertEqual(self.current()._state["report_sequence"], 1)
        self.assertEqual(self._task(60546)["progress"], 1)
        self.assertEqual([frame.command for frame in frames], [28007, 84333, 84331])


if __name__ == "__main__":
    import unittest
    unittest.main()
