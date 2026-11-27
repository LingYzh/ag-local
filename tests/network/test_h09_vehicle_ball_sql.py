"""Authenticated VehicleBall protocol and SQLite atomicity on disposable saves."""
from copy import deepcopy
from itertools import count
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h09_vehicle_ball_projector as mode
from v5_server.business import h09_vehicle_ball_rules as rules
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h07_account_snapshot import OwnAccountPlan
from tools.deploy.migrate_sqlite_save import canonical
from v5_server.business.h09_confirmed_effects import verify_reconstruction
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame, FramingError


def sql_fixture_namespace():
    source = Path("qa/resume-20261110/policy10_sql_qa.py").read_text(encoding="utf-8").split("cases = []")[0]
    source = source.replace("OUT.mkdir()", "pass").replace(
        "h09_state_parts.StateParts._check_aliases = debug_check", "pass").replace("auth.NOW = NOW", "pass")
    namespace = {"__name__": "isolated_sql_fixture",
                 "__file__": str(Path("qa/resume-20261110/policy10_sql_qa.py").resolve())}
    exec(compile(source, "isolated_sql_fixture", "exec"), namespace)
    return namespace


class VehicleBallSqlTests(TestCase):
    def setUp(self):
        namespace = sql_fixture_namespace()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp_root = Path(temp.name)
        namespace["OUT"] = self.temp_root / "primary"
        namespace["OUT"].mkdir()
        self.prepare_factory = namespace["prepare"]
        self.auth = namespace["auth"]
        self.addCleanup(setattr, self.auth, "NOW", self.auth.NOW)
        self.auth.NOW = namespace["NOW"]
        self.path, _, self.inputs, self.config = namespace["prepare"](True)
        self.seed_provider = {"using_vehicle": 50111}
        self.plan, self.session = self._make_plan("save.sqlite3", self.seed_provider)
        self.ids = count(2**40)
        self.open()

    def _inject_seed_provider(self, plan, provider):
        records = [dict(row) for row in plan._provider_records if row["command"] != 89701]
        records.append({"command": 89701, "message": "p89_pb.sc_89701", "values": deepcopy(provider)})
        plan._provider_records = tuple(records)
        plan._items = tuple(plan._items) + ((89701, "snapshot", "p89_pb.sc_89701"),)

    def _make_plan(self, filename, provider, *, inputs=None, config=None, path=None):
        inputs = inputs or self.inputs
        config = dict(config or self.config, path=str((path or self.path) / filename))
        plan = OwnAccountPlan(
            inputs.artifact("schema"), inputs.artifact("content_config"),
            inputs.artifact("seed"), inputs.artifact("login_plan"),
            session_config_sha256=inputs.approved["artifacts"]["local_session_config"]["sha256"],
            clock=lambda: self.auth.NOW)
        plan.configure_navigation(inputs.artifact("navigation_catalog"),
            inputs.approved["artifacts"]["navigation_catalog"]["sha256"])
        plan.configure_progression(inputs.artifact("progression_catalog"),
            inputs.approved["artifacts"]["progression_catalog"]["sha256"])
        self._inject_seed_provider(plan, provider)
        plan.configure_settings(canonical(config))
        raw = inputs.artifact("local_session_config")
        _, session = self.auth._parse_local_session_config(
            raw, expected_mode=json.loads(raw)["mode"], broker_mode="authentication")
        plan._gm_user_id = session.user_id
        self.addCleanup(plan.close)
        return plan, session

    def open(self, expected_provider=None):
        self.game, self.broker = self.auth.authenticate(self.plan, self.session)
        self.index = 0
        frames = self.handle(ClientFrame(10200, 0, 0, b"", 8))
        self.game.responses_sent(frames)
        providers = [frame for frame in frames if frame.command == 89701]
        self.assertEqual(len(providers), 1)
        self.assertEqual(self.plan._codec.decode("p89_pb.sc_89701", providers[0].body),
                         self.seed_provider if expected_provider is None else expected_provider)
        self.assertLess([frame.command for frame in frames].index(89701),
                        [frame.command for frame in frames].index(10201))

    def handle(self, frame):
        with self.auth.forbid_scan()[0], self.auth.forbid_scan()[1]:
            return self.game.handle(frame)

    def call(self, command, request):
        package = command // 1000
        self.index += 1
        body = self.plan._codec.encode(f"p{package}_pb.cs_{command}", request)
        frame = ClientFrame(command, self.index, self.game._highest_server_index, body, 8)
        frames = self.handle(frame)
        self.game.responses_sent(frames)
        response = next(frame for frame in frames if frame.command == command + 1)
        return self.plan._codec.decode(f"p{package}_pb.sc_{command+1}", response.body), frames, frame

    def current(self):
        return self.plan._sqlite_runtime.role_state["gear_projectors"][mode.REPLAY_KEY]

    def cold(self):
        projectors = self.plan._sqlite_runtime.role_state.get("gear_projectors", {})
        expected_provider = (projectors[mode.REPLAY_KEY].render_into({})[89701]
                             if mode.REPLAY_KEY in projectors else self.seed_provider)
        self.game.close()
        self.plan.close()
        self.plan, self.session = self._make_plan("save.sqlite3", self.seed_provider)
        self.open(expected_provider)

    def _new_provider_plan(self, provider, filename):
        self.prepare_factory.__globals__["OUT"] = self.temp_root / Path(filename).stem
        self.prepare_factory.__globals__["OUT"].mkdir()
        path, _, inputs, config = self.prepare_factory(True)
        plan, session = self._make_plan("save.sqlite3", provider, inputs=inputs, config=config, path=path)
        game, broker = self.auth.authenticate(plan, session)
        frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
        game.responses_sent(frames)
        result = next(plan._codec.decode("p89_pb.sc_89701", frame.body)
                      for frame in frames if frame.command == 89701)
        return plan, session, game, result

    def test_cold_open_repeated_play_and_task_reward_reconstruction(self):
        report = {"activity_id": rules.ACTIVITY_ID, "stage_id": 50101,
                  "kv_list": [{"key": 1, "value": 4}, {"key": 2, "value": 3}],
                  "buffs": [1001], "is_pass": 1}
        first, frames, _ = self.call(89702, report)
        self.assertEqual(first, {"result": 0})
        commands = [frame.command for frame in frames]
        self.assertIn(89701, commands)
        self.assertIn(28007, commands)
        provider = self.plan._codec.decode("p89_pb.sc_89701",
            next(frame.body for frame in frames if frame.command == 89701))
        self.assertEqual(provider, {"stages": [50101], "using_vehicle": 50111,
                                    "unlock_buffs": [{"key": 1001, "value": 0}]})
        state = self.current().private_state_dto()
        self.assertEqual((state["kills"], state["merges"], state["play_sequence"]), (4, 3, 1))
        task_rows = self.plan._sqlite_runtime.task_state["projector"].tasks
        self.assertEqual(task_rows[50101001]["progress"], 1)
        self.assertEqual(task_rows[50101002]["progress"], 0)
        task_claim, _, _ = self.call(28010, {"id": 50101001})
        self.assertEqual(task_claim["result"], 0)
        self.assertEqual(task_claim["reward_list"], [
            {"id": 1, "num": 80}, {"id": 40104, "num": 10}, {"id": 2, "num": 100000}])
        self.assertEqual(self.plan._sqlite_runtime.task_state["projector"].tasks[
            50101001]["complete_flag"], 1)

        second, _, _ = self.call(89702, report)
        self.assertEqual(second, {"result": 0})
        self.assertEqual((self.current()._state["kills"], self.current()._state["merges"],
                          self.current()._state["play_sequence"]), (8, 6, 2))
        self.assertEqual(self.plan._sqlite_runtime.task_state["projector"].tasks[
            50101001]["complete_flag"], 1)
        committed = self.current().private_state_dto()
        self.cold()
        self.assertEqual(self.current().private_state_dto(), committed)
        self.assertEqual(self.plan._sqlite_runtime.task_state["projector"].tasks[
            50101001]["complete_flag"], 1)
        self.assertGreater(verify_reconstruction(self.plan._settings_store.backend)["commits"], 0)
        before_reclaim = self.auth.summary(self.plan)
        replayed_claim, _, _ = self.call(28010, {"id": 50101001})
        self.assertEqual(replayed_claim["result"], 0)
        self.assertEqual(replayed_claim.get("reward_list", []), [])
        self.assertEqual(self.auth.summary(self.plan), before_reclaim)

    def test_transport_resend_does_not_commit_or_replay_after_cold_open(self):
        report = {"activity_id": rules.ACTIVITY_ID, "stage_id": 50101,
                  "kv_list": [{"key": 1, "value": 4}, {"key": 2, "value": 3}],
                  "buffs": [1001], "is_pass": 1}
        first, _, request_frame = self.call(89702, report)
        self.assertEqual(first, {"result": 0})
        before = self.auth.summary(self.plan)
        accepted = self.current().private_state_dto()
        with self.assertRaises(InitializationError):
            self.handle(request_frame)
        self.assertEqual(self.auth.summary(self.plan), before)
        self.cold()
        self.assertEqual(self.current().private_state_dto(), accepted)
        self.assertEqual(self.current()._state["play_sequence"], 1)

    def test_protocol_selection_unlock_claim_replay_and_claimed_buff_does_not_relit(self):
        report = {"activity_id": rules.ACTIVITY_ID, "stage_id": 50101,
                  "kv_list": [], "buffs": [1001, 1002], "is_pass": 1}
        self.assertEqual(self.call(89702, report)[0], {"result": 0})
        self.assertEqual(self.call(89704, {"activity_id": rules.ACTIVITY_ID, "vehicle": 50112})[0], {"result": 0})
        self.assertEqual(self.call(89708, {"activity_id": rules.ACTIVITY_ID, "buff_id": 1001})[0], {"result": 0})
        store = self.plan._settings_store.backend
        before = self.auth.summary(self.plan)
        store._conn.execute("""CREATE TEMP TRIGGER reject_buff_receipt BEFORE INSERT ON claim_receipts
            WHEN NEW.family='vehicle_ball_buff' BEGIN SELECT RAISE(ABORT,'test rollback'); END""")
        try:
            with self.assertRaises((InitializationError, StoreError)):
                self.call(89706, {"activity_id": rules.ACTIVITY_ID, "buff_id": 1001})
        finally:
            store._conn.execute("DROP TRIGGER reject_buff_receipt")
        self.assertEqual(self.auth.summary(self.plan), before)
        self.cold()
        claim, claim_frames, _ = self.call(89706, {"activity_id": rules.ACTIVITY_ID, "buff_id": 1001})
        self.assertEqual(claim, {"result": 0, "reward_list": [{"id": 1, "num": 10}]})
        self.assertIn(89701, [frame.command for frame in claim_frames])
        state = self.current().private_state_dto()
        self.assertEqual(next(row["value"] for row in state["unlock_buffs"] if row["key"] == 1001), 1)
        self.cold()
        store = self.plan._settings_store.backend
        key = canonical(["vehicle-ball-buff-v1", store.save_id, rules.ACTIVITY_ID, 1001]).decode("ascii")
        self.assertEqual(store.receipt(key)["result"], {"items": claim["reward_list"]})

        unlock, unlock_frames, _ = self.call(89708, {"activity_id": rules.ACTIVITY_ID, "buff_id": 1001})
        self.assertEqual(unlock, {"result": 0})
        self.assertNotIn(89701, [frame.command for frame in unlock_frames])
        self.assertEqual(next(row["value"] for row in self.current()._state["unlock_buffs"]
                              if row["key"] == 1001), 1)
        before_repeat = self.auth.summary(self.plan)
        repeated_claim, _, _ = self.call(89706, {"activity_id": rules.ACTIVITY_ID, "buff_id": 1001})
        self.assertEqual(repeated_claim, {"result": 2})
        self.assertEqual(self.auth.summary(self.plan), before_repeat)
        self.assertEqual(next(row["value"] for row in self.current()._state["unlock_buffs"]
                              if row["key"] == 1001), 1)

    def test_codec_framing_and_sql_failures_leave_role_state_uncommitted(self):
        from v5_server.business import h07_account_snapshot as account

        request = {"activity_id": rules.ACTIVITY_ID, "stage_id": 50101,
                   "kv_list": [{"key": 1, "value": 5}], "buffs": [1001], "is_pass": 1}
        encode, encode_frame = self.plan._codec.encode, account.encode_server_frame

        def fail_provider(message, payload):
            if message == "p89_pb.sc_89701":
                raise CodecError("injected-vehicle-ball-provider-body")
            return encode(message, payload)

        def fail_result_frame(value):
            if value.command == 89703:
                raise FramingError("injected-vehicle-ball-result-frame")
            return encode_frame(value)

        for failure_name in ("provider-codec", "result-frame", "sqlite-commit"):
            with self.subTest(failure=failure_name):
                if failure_name == "provider-codec":
                    failure = patch.object(self.plan._codec, "encode", side_effect=fail_provider)
                elif failure_name == "result-frame":
                    failure = patch.object(account, "encode_server_frame", side_effect=fail_result_frame)
                else:
                    failure = patch.object(self.plan._settings_store.backend, "commit",
                        side_effect=StoreError("injected-vehicle-ball-sql"))
                before = self.auth.summary(self.plan)
                old_projectors = self.plan._sqlite_runtime.role_state.get("gear_projectors", {})
                old_projector_keys = set(old_projectors)
                old_vehicle_state = (deepcopy(old_projectors[mode.REPLAY_KEY].private_state_dto())
                                     if mode.REPLAY_KEY in old_projectors else None)
                old_task_state = deepcopy(self.plan._sqlite_runtime.task_state["projector"].tasks)
                sequence = (self.game._last_request_index, self.game._last_ack,
                            self.game._highest_server_index, self.game._next_server_index)
                with failure, self.assertRaises((InitializationError, CodecError, FramingError, StoreError)):
                    self.call(89702, request)
                self.assertEqual(self.auth.summary(self.plan), before)
                projectors = self.plan._sqlite_runtime.role_state.get("gear_projectors", {})
                self.assertEqual(set(projectors), old_projector_keys)
                current_state = (projectors[mode.REPLAY_KEY].private_state_dto()
                                 if mode.REPLAY_KEY in projectors else None)
                self.assertEqual(current_state, old_vehicle_state)
                self.assertEqual(self.plan._sqlite_runtime.task_state["projector"].tasks,
                                 old_task_state)
                self.assertEqual((self.game._last_request_index, self.game._last_ack,
                                  self.game._highest_server_index, self.game._next_server_index), sequence)
                self.cold()

        self.assertEqual(self.call(89702, request)[0], {"result": 0})
        self.assertEqual(self.current()._state["kills"], 5)

    def test_nonempty_legacy_provider_and_claimed_buff_are_preserved(self):
        provider = {"stages": [50101], "using_vehicle": 50112,
                    "unlock_buffs": [{"key": 1001, "value": 1},
                                     {"key": 1002, "value": 0}]}
        plan, session, game, actual = self._new_provider_plan(provider, "old-provider.sqlite3")
        self.assertEqual(actual, provider)

        def call(plan, game, index, command, request):
            body = plan._codec.encode(f"p{command // 1000}_pb.cs_{command}", request)
            frames = game.handle(ClientFrame(command, index, game._highest_server_index, body, 8))
            game.responses_sent(frames)
            result = plan._codec.decode(f"p{command // 1000}_pb.sc_{command+1}",
                next(frame.body for frame in frames if frame.command == command + 1))
            return result, frames

        unlock, unlock_frames = call(plan, game, 1, 89708,
            {"activity_id": rules.ACTIVITY_ID, "buff_id": 1001})
        self.assertEqual(unlock, {"result": 0})
        self.assertNotIn(89701, [frame.command for frame in unlock_frames])
        self.assertEqual(call(plan, game, 2, 89706,
            {"activity_id": rules.ACTIVITY_ID, "buff_id": 1001})[0],
            {"result": 2})
        claim, frames = call(plan, game, 3, 89706,
            {"activity_id": rules.ACTIVITY_ID, "buff_id": 1002})
        self.assertEqual(claim, {"result": 0, "reward_list": [{"id": 1, "num": 10}]})
        self.assertIn(89701, [frame.command for frame in frames])
        game.close()
        plan.close()
