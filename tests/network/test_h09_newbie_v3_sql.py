"""Authenticated modern-newbie SQLite checks on disposable generated saves.

This is SQL/RPC evidence through the real account plan, Codec, outer frame
codec, task owners, grant bridges and SQLite writer. The account is a
synthetic disposable fixture; it does not start a listener or game client.
"""
from copy import deepcopy
from datetime import datetime, timezone
import importlib
from itertools import count
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h07_account_snapshot as account
from v5_server.business import h08_hero_choice
from v5_server.business import h07_initialization as initialization
from v5_server.business import h07_hero_fragment_exchange as hero_fragments
from v5_server.business import h08_profile as profile
from v5_server.business import h09_newbie_v3 as claims
from v5_server.business import h09_newbie_v3_data as data
from v5_server.business import h09_newbie_v3_tasks as course_tasks
from v5_server.business import h08_prologue_rules
from v5_server.business.h07_gear_rpc import ReplayCheckpoint
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_history import HistoryView
from v5_server.business.h09_sqlite_store import StoreError, canonical
from v5_server.network.codec import CodecError
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_wire import AppFrame
from v5_server.network.framing import (
    ClientFrame,
    FramingError,
    decode_client_frame,
    decode_server_frame,
    encode_client_frame,
    encode_server_frame,
)
from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture


_ROOT = Path(__file__).resolve().parents[2]
_QA_DIR = _ROOT / "qa" / "resume-20261116"
_NOW = int(datetime(2026, 11, 16, 22, 0, tzinfo=timezone.utc).timestamp())


def _varint(value):
    output = bytearray()
    while value >= 0x80:
        output.append((value & 0x7F) | 0x80)
        value >>= 7
    output.append(value)
    return bytes(output)


def _report_body(session, *, elapsed_ms=45_144):
    def varint_field(number, value):
        return _varint(number << 3) + _varint(value)

    def bytes_field(number, value):
        return _varint((number << 3) | 2) + _varint(len(value)) + value

    packed_ids = _varint(24) + _varint(34)
    packed_values = _varint(9_997) + _varint(1)
    nested = (varint_field(2, elapsed_ms) + varint_field(3, 0)
              + bytes_field(14, packed_ids) + bytes_field(15, packed_values))
    return (varint_field(1, session.battle_id)
            + varint_field(2, session.player_id)
            + varint_field(3, 1) + bytes_field(4, nested))


def _modern_factory_namespace(output_dir, now):
    """Load the established offline SQL builder with the V11 factory pinned."""
    source_path = _ROOT / "qa" / "resume-20261110" / "policy10_sql_qa.py"
    source = source_path.read_text(encoding="utf-8").split("cases = []", 1)[0]
    source = source.replace(
        "OUT = ROOT/'qa/resume-20261110'/('policy10-sql-' + str(uuid.uuid4()))\nOUT.mkdir()",
        "OUT = ROOT/'qa/resume-20261116'",
    )
    source = source.replace("NOW = int(time.time())", f"NOW = {now}")
    source = source.replace(
        "fresh.build_fresh_save(fresh.FRESH_PRESET,",
        "fresh.build_modern_fresh_save(",
    )
    source = source.replace(
        "fresh.FRESH_POLICY)", "fresh.FRESH_POLICY_V11)",
    ).replace(
        "fresh.FRESH_PRESET)", "fresh.FRESH_PRESET_V9)",
    )
    source = source.replace(
        "h09_state_parts.StateParts._check_aliases = debug_check", "pass",
    )
    namespace = {"__name__": "newbie_v3_sql_disposable_fixture"}
    exec(compile(source, str(source_path), "exec"), namespace)
    namespace["OUT"] = Path(output_dir)
    namespace["NOW"] = now
    namespace["previous_auth_now"] = namespace["auth"].NOW
    namespace["auth"].NOW = now
    return namespace


class _ModernSqlFixture:
    def __init__(self, namespace, skip=True):
        path, _identity, inputs, config = namespace["prepare"](skip)
        self.auth = namespace["auth"]
        self.path = path
        self.inputs = inputs
        self.config = config
        self.plan, self.session = self.auth.make_plan(
            inputs, config, path / "save.sqlite3",
        )
        self.plan._clock = lambda: self.auth.NOW
        self.index = 0
        self.game = None
        self.broker = None
        self.closed = False

    def close(self):
        if self.closed:
            return
        if self.game is not None:
            self.game.close()
            self.game = None
        self.plan.close()
        self.closed = True

    def open(self):
        self.plan._clock = lambda: self.auth.NOW
        self.game, self.broker = self.auth.authenticate(self.plan, self.session)
        self.index = 0
        frame = decode_client_frame(encode_client_frame(
            ClientFrame(10200, 0, 0, b"", 8),
        ))
        frames = self.handle(frame)
        self.game.responses_sent(frames)
        self.init_frames = frames
        return frames

    def handle(self, frame):
        first, second = self.auth.forbid_scan()
        with first, second:
            return self.game.handle(frame)

    def call(self, command, request, *, raw_body=None):
        package = command // 1000
        self.index += 1
        body = (self.plan._codec.encode(f"p{package}_pb.cs_{command}", request)
                if raw_body is None else raw_body)
        frame = ClientFrame(
            command, self.index, self.game._highest_server_index, body, 8,
        )
        frame = decode_client_frame(encode_client_frame(frame))
        frames = self.handle(frame)
        self.game.responses_sent(frames)
        for outbound in frames:
            self.assert_frame_roundtrip(outbound)
        response_frame = next(row for row in frames if row.command == command + 1)
        response = self.plan._codec.decode(
            f"p{package}_pb.sc_{command + 1}", response_frame.body,
        )
        return response, frames, frame

    @staticmethod
    def assert_frame_roundtrip(frame):
        if decode_server_frame(encode_server_frame(frame)) != frame:
            raise AssertionError("server frame roundtrip changed frame")

    def cold(self):
        self.close()
        first, second = self.auth.forbid_scan()
        with first, second:
            self.plan, self.session = self.auth.make_plan(
                self.inputs, self.config, self.path / "save.sqlite3",
            )
        self.closed = False
        self.open()

    def reconnect(self):
        if self.game is not None:
            self.game.close()
        self.open()

    def state_summary(self):
        runtime = self.plan._sqlite_runtime
        settings = self.plan._settings_store.snapshot()
        store = runtime.store
        role_owner = runtime.role_state.get("task_projector")
        task_owner = runtime.task_state.get("projector")
        from v5_server.business.h07_gear_rpc import (
            preview_values_with_balances,
            replay_provider_values,
        )

        values = self.plan._role_replay_values(settings, self.plan._now())
        values = replay_provider_values(values, runtime.role_state["gear_projectors"])
        own = runtime.role_state["own"]
        values[14009] = own
        values = preview_values_with_balances(
            values, runtime.role_state["balances"], runtime.role_state["sources"],
        )
        newbie = runtime.role_state.get("gear_projectors", {}).get(
            (59011, "newbie-v3"),
        )
        return {
            "summary": self.auth.summary(self.plan),
            "settings_revision": settings["revision"],
            "commit_id": store.commit_id,
            "frontier": {name: head.count for name, head in store.heads.items()},
            "receipts": self.plan._settings_store.backend._conn.execute(
                "SELECT receipt_key,family,input_sha256,source_seq,origin,result_payload "
                "FROM claim_receipts ORDER BY receipt_key",
            ).fetchall(),
            "newbie": None if newbie is None else newbie.private_state_dto(),
            "role_tasks": (None if role_owner is None else deepcopy(role_owner.tasks)),
            "published_tasks": (None if task_owner is None else deepcopy(task_owner.tasks)),
            "own": deepcopy(own),
            "profile": deepcopy(values.get(32009)),
            "item_inventory": deepcopy(values.get(17007)),
            "material_inventory": deepcopy(values.get(17009)),
            "servants": deepcopy(values.get(46011)),
        }


class NewbieV3SqlTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(
            dir=_QA_DIR, prefix="newbie-sql-",
        )
        self.addCleanup(self.temp.cleanup)
        self.fx, self.namespace = self._make_fixture("primary")

    def _make_fixture(self, name, *, skip=True):
        output_dir = Path(self.temp.name) / name
        output_dir.mkdir()
        namespace = _modern_factory_namespace(output_dir, _NOW)
        self.addCleanup(
            setattr, namespace["auth"], "NOW", namespace["previous_auth_now"],
        )
        fixture = _ModernSqlFixture(namespace, skip=skip)
        self.addCleanup(fixture.close)
        return fixture, namespace

    def _provider(self, frames=None):
        frames = self.fx.init_frames if frames is None else frames
        rows = [row for row in frames if row.command == 59011]
        self.assertEqual(len(rows), 1, [row.command for row in frames])
        self.assertNotIn(59001, [row.command for row in frames])
        return self.fx.plan._codec.decode("p59_pb.sc_59011", rows[0].body)

    def _decoded(self, frames, command, message):
        rows = [row for row in frames if row.command == command]
        self.assertEqual(len(rows), 1, [row.command for row in frames])
        return self.fx.plan._codec.decode(message, rows[0].body)

    @staticmethod
    def _owned_hero_ids(own):
        return {
            row["hero_base_info"]["id"]
            for row in own["hero_info_list"]
            if type(row) is dict and type(row.get("hero_base_info")) is dict
            and type(row["hero_base_info"].get("id")) is int
        }

    @staticmethod
    def _asset_amount(provider, field, item_id):
        if type(provider) is not dict or type(provider.get(field)) is not list:
            return 0
        return sum(
            row.get("num", 0)
            for row in provider[field]
            if type(row) is dict and row.get("id") == item_id
        )

    def _fault(self, fixture, kind, *, initialization_reply=False):
        codec = fixture.plan._codec
        original_encode = codec.encode
        if kind == "codec":
            def fail_body(message, payload):
                if message == "p59_pb.sc_59011":
                    raise CodecError("injected-newbie-v3-body")
                return original_encode(message, payload)

            return patch.object(codec, "encode", side_effect=fail_body)
        if kind == "frame" and initialization_reply:
            return patch.object(
                initialization, "encode_server_frame",
                side_effect=FramingError("injected-newbie-v3-init-frame"),
            )
        if kind == "frame":
            original_frame = account.encode_server_frame

            def fail_frame(frame):
                if frame.command == 59011:
                    raise FramingError("injected-newbie-v3-rpc-frame")
                return original_frame(frame)

            return patch.object(account, "encode_server_frame", side_effect=fail_frame)
        if kind == "sql":
            return patch.object(
                fixture.plan._settings_store.backend,
                "commit",
                side_effect=StoreError("injected-newbie-v3-sql"),
            )
        raise AssertionError(f"unknown fault kind: {kind}")

    def _normal_prologue_runtime(self, label):
        from tests.network.test_h08_prologue_rpc import _prologue_common
        from v5_server.business.h08_battle_session import BattleSessions

        fx, _namespace = self._make_fixture(label, skip=False)
        login_frames = fx.open()
        dormant = self._decoded(login_frames, 59011, "p59_pb.sc_59011")
        self.assertEqual(dormant["trigger_time"], 0)
        self.assertEqual(dormant["newbie_sign"]["now_sign_times"], 0)
        anchor = fx.auth.NOW
        battle_ids = count(2**40)
        sessions = BattleSessions(
            lambda owner: owner is fx.game,
            id_factory=lambda: next(battle_ids),
        )
        fx.plan._battle_sessions = sessions
        fx.plan._battle_udp_port = 32101
        return fx, BattleEndpoint(sessions), sessions, _prologue_common, anchor

    def _enter_normal_stage(self, fx, endpoint, sessions, common_builder,
                            stage_id, timestamp):
        from v5_server.network.battle_report import PrologueReport

        fx.auth.NOW = timestamp
        entry, entry_frames, _request = fx.call(54030, {
            "common_info": common_builder(stage_id),
            "is_restarted_battle": 0,
        })
        self.assertEqual(entry["result"], 0, f"stage entry {stage_id}")
        session = sessions.current()
        self.assertIsNotNone(session)
        self.assertEqual(session.mode, "prologue")
        self.assertEqual(session.stage_id, stage_id)
        self.assertIn(54003, [row.command for row in entry_frames])

        player_id = fx.game._base._broker._config.user_id
        peer_key = ("newbie-sql-synthetic-battle", session.battle_id)
        peer = SimpleNamespace(ready=False)
        ready_body = _varint(8) + _varint(player_id) + _varint(16) + _varint(session.battle_id)
        ready = endpoint._application(
            peer_key, peer, AppFrame(1, 130, ready_body, rpc_id=1),
        )
        self.assertTrue(any(frame.opcode == 125 for frame in ready))
        report_replies = endpoint._application(
            peer_key, peer, AppFrame(1, 132, _report_body(session), rpc_id=2),
        )
        self.assertTrue(any(frame.opcode == 134 for frame in report_replies))
        self.assertIs(type(session.report), PrologueReport)
        self.assertEqual(session.report.outcome, 1)
        return session

    def _settle_normal_stage(self, fx, session, stage_id):
        settled, frames, _request = fx.call(54032, {"battle_id": session.battle_id})
        self.assertEqual(settled["result"], 0, f"stage settlement {stage_id}")
        result = settled["battle_result"]
        self.assertEqual(result["result"], 1)
        self.assertEqual(result["dest"], stage_id)
        self.assertEqual(result["clear_times"], 1)
        progress = self._decoded(frames, 24009, "p24_pb.sc_24009")
        row = next(item for item in progress["user_chapter_list"]
                   if item["id"] == stage_id)
        self.assertEqual(row["clear_times"], 1)
        return settled, frames

    def test_skip_fresh_authenticated_login_emits_modern_dormant_course(self):
        fx = self.fx
        original_seed = deepcopy(fx.plan._seed)
        before = fx.state_summary()
        self.assertEqual(before["summary"]["heads"]["login"], 0)
        self.assertEqual(before["summary"]["receipts"], 0)

        first_login_anchor = fx.auth.NOW
        frames = fx.open()
        provider = self._provider(frames)
        commands = [row.command for row in frames]
        self.assertEqual(provider["trigger_time"], first_login_anchor)
        self.assertEqual(provider["version_id"], 3)
        self.assertEqual(provider["newbie_sign"]["now_sign_times"], 0)
        self.assertEqual(provider["newbie_sign"]["last_sign_timestamp"], 0)
        self.assertEqual(provider.get("got_pt_id_list", []), [])
        self.assertEqual(
            provider.get("newbie_level_reward", {}).get("received_level_list", []),
            [],
        )
        self.assertEqual(fx.plan._sqlite_runtime.actual_login_state["login_days"], 1)

        runtime = fx.plan._sqlite_runtime
        role_owner = runtime.role_state.get("task_projector")
        task_owner = runtime.task_state.get("projector")
        self.assertIsNotNone(role_owner)
        self.assertIsNotNone(task_owner)
        for owner in (role_owner, task_owner):
            self.assertEqual(len(set(owner.tasks) & data.MAIN_TASK_ID_SET), 91)
            self.assertEqual(len(set(owner.tasks) & data.OFFER_TASK_ID_SET), 1)
        self.assertLess(commands.index(59011), commands.index(10201))
        self.assertEqual(fx.plan._seed, original_seed)

        after = fx.state_summary()
        self.assertEqual(after["summary"]["days"], 1)
        self.assertEqual(after["summary"]["heads"]["login"], 1)
        newbie_claim_receipts = [row for row in after["receipts"]
                                 if row[1] in {
                                     "newbie_v3_sign", "newbie_v3_level",
                                     "newbie_v3_point",
                                 }]
        self.assertEqual(newbie_claim_receipts, [])
        self.assertCountEqual(
            [row[1] for row in after["receipts"]],
            ["actual_login", "weekly_period"],
        )

    def test_normal_fresh_save_activates_after_accepted_1030007_clear(self):
        fx, endpoint, sessions, common_builder, login_anchor = \
            self._normal_prologue_runtime("normal-prologue")
        login_frames = fx.init_frames
        chapter = self._decoded(login_frames, 24009, "p24_pb.sc_24009")
        self.assertEqual(chapter.get("user_chapter_list", []), [])

        for stage_id in range(1030001, 1030008):
            accepted_clear_time = login_anchor + stage_id - 1030000
            session = self._enter_normal_stage(
                fx, endpoint, sessions, common_builder, stage_id,
                accepted_clear_time,
            )
            _settled, settle_frames = self._settle_normal_stage(
                fx, session, stage_id,
            )
            if stage_id != 1030007:
                self.assertNotIn(59011, [row.command for row in settle_frames])
            else:
                settlement_commands = [row.command for row in settle_frames]
                self.assertEqual(settlement_commands.count(59011), 1)
                self.assertLess(settlement_commands.index(59011),
                                settlement_commands.index(54033))
                provider = self._provider(settle_frames)
                self.assertEqual(provider["trigger_time"], accepted_clear_time)
                self.assertEqual(provider["newbie_sign"]["now_sign_times"], 0)
                activated = fx.state_summary()["newbie"]
                self.assertEqual(activated["trigger_time"], accepted_clear_time)
                self.assertEqual(activated["sign_times"], 0)
                accepted = [row for row in fx.plan._settings_store.snapshot()["role_transactions"]
                            if row.get("kind") == "chapter_mainline_clear"
                            and row.get("target_id") == 1030007]
                self.assertEqual(len(accepted), 1)
                self.assertEqual(accepted[0]["timestamp"], accepted_clear_time)
                runtime = fx.plan._sqlite_runtime
                for owner in (runtime.role_state["task_projector"],
                              runtime.task_state["projector"]):
                    self.assertEqual(len(set(owner.tasks) & data.MAIN_TASK_ID_SET), 91)
                    self.assertEqual(len(set(owner.tasks) & data.OFFER_TASK_ID_SET), 1)

        final = fx.state_summary()
        self.assertEqual(final["newbie"]["origin"], "fresh")
        self.assertEqual(final["newbie"]["trigger_time"], login_anchor + 7)
        self.assertEqual(final["newbie"]["sign_times"], 0)
        self.assertFalse(any(
            row[1] in {"newbie_v3_sign", "newbie_v3_level", "newbie_v3_point"}
            for row in final["receipts"]
        ))
        fx.cold()
        active_provider = self._decoded(
            fx.init_frames, 59011, "p59_pb.sc_59011",
        )
        self.assertEqual(active_provider["trigger_time"], login_anchor + 7)
        cold = fx.state_summary()
        for key in ("receipts", "newbie", "role_tasks", "published_tasks",
                    "own", "profile", "item_inventory", "material_inventory",
                    "servants"):
            self.assertEqual(cold[key], final[key], key)

    def test_normal_1030007_activation_body_frame_and_sql_failures_are_atomic(self):
        allowed = (InitializationError, CodecError, FramingError, StoreError)
        for kind in ("codec", "frame", "sql"):
            with self.subTest(failure=kind):
                fx, endpoint, sessions, common_builder, anchor = \
                    self._normal_prologue_runtime(f"activation-failure-{kind}")
                try:
                    for stage_id in range(1030001, 1030007):
                        clear_time = anchor + stage_id - 1030000
                        session = self._enter_normal_stage(
                            fx, endpoint, sessions, common_builder,
                            stage_id, clear_time,
                        )
                        _settled, frames = self._settle_normal_stage(
                            fx, session, stage_id,
                        )
                        self.assertNotIn(59011, [row.command for row in frames])

                    activation_time = anchor + 7
                    session = self._enter_normal_stage(
                        fx, endpoint, sessions, common_builder,
                        1030007, activation_time,
                    )
                    before = fx.state_summary()
                    response = None
                    raised = None
                    try:
                        with self._fault(fx, kind):
                            try:
                                response, _frames, _ = fx.call(
                                    54032, {"battle_id": session.battle_id},
                                )
                            except allowed as error:
                                raised = error
                    finally:
                        self.assertFalse(session.settled)
                    if response is not None:
                        self.assertEqual(response["result"], 2)
                    else:
                        self.assertIsNotNone(raised)
                    self.assertEqual(fx.state_summary(), before)
                finally:
                    fx.close()

    def test_first_sign_receipt_and_natural_assets_survive_cold_replay(self):
        fx = self.fx
        fx.open()
        initial_profile = self._decoded(
            fx.init_frames, profile.PROVIDER_COMMAND, "p32_pb.sc_32009",
        )
        self.assertIn(32012, profile.RPC_SPECS)
        self.assertIn(32014, profile.RPC_SPECS)
        signature = "Modern newbie SQL profile"
        sign_reply, _sign_frames, _ = fx.call(32012, {"sign": signature})
        self.assertEqual(sign_reply["result"], 0)
        # Clear the selected public hero list through the existing owner RPC;
        # no hero grant or profile mutation is fabricated for this SQL check.
        heroes_reply, _heroes_frames, _ = fx.call(32014, {"heroes": []})
        self.assertEqual(heroes_reply["result"], 0)
        profile_before_claim = fx.state_summary()["profile"]
        self.assertEqual(profile_before_claim["sign"], signature)
        self.assertEqual(profile_before_claim["heroes"], [])
        for field in ("icon", "icon_frame", "information_background_id", "chat_bubble"):
            self.assertEqual(profile_before_claim[field], initial_profile[field])
        before = fx.state_summary()
        owned_before = self._owned_hero_ids(before["own"])
        self.assertEqual(owned_before, {1084, 1039, 1148})
        initial_reward = data.get_sign_reward(1)
        hero_id = initial_reward[0]["id"]
        fragment_id = hero_fragments.HERO_FRAGMENT_RULES[hero_id][2]
        self.assertNotIn(hero_id, owned_before)
        settings = fx.plan._settings_store.snapshot()
        from v5_server.business.h07_gear_rpc import (
            preview_values_with_balances,
            replay_provider_values,
        )

        expected_values = fx.plan._role_replay_values(settings, fx.auth.NOW)
        expected_values = replay_provider_values(
            expected_values, fx.plan._sqlite_runtime.role_state["gear_projectors"],
        )
        expected_values[14009] = deepcopy(before["own"])
        expected_values[32009] = deepcopy(profile_before_claim)
        expected_values = preview_values_with_balances(
            expected_values,
            fx.plan._sqlite_runtime.role_state["balances"],
            fx.plan._sqlite_runtime.role_state["sources"],
        )
        expected_first_acquisition = h08_hero_choice.first_hero_acquisition(
            deepcopy(before["own"]), expected_values, hero_id, fx.auth.NOW,
        )
        expected_profile = expected_first_acquisition.provider_updates.get(
            32009, profile_before_claim,
        )

        response, frames, _ = fx.call(59012, {})
        self.assertEqual(response["result"], 0)
        self.assertEqual(response["reward_list"], initial_reward)
        earned_targets = h08_hero_choice.hero_targets(hero_id, allow_choice_templates=True)
        for kind, ids in earned_targets.items():
            view = fx.plan._sqlite_runtime.store.index_set('role-target:' + kind)
            self.assertTrue(all(ident in view for ident in ids), kind)
        commands = [row.command for row in frames]
        self.assertIn(17023, commands)
        self.assertLess(commands.index(17023), commands.index(59013))
        self.assertLess(commands.index(59013), commands.index(59011))

        after = fx.state_summary()
        self.assertEqual(after["settings_revision"], before["settings_revision"] + 1)
        self.assertEqual(after["frontier"]["role"], before["frontier"]["role"] + 1)
        receipt_rows = [row for row in after["receipts"]
                        if row[1] == "newbie_v3_sign"]
        self.assertEqual(len(receipt_rows), 1)
        receipt_key, family, _digest, source_seq, origin, result_payload = receipt_rows[0]
        self.assertEqual(family, "newbie_v3_sign")
        self.assertEqual(origin, "mutation")
        save_id = fx.plan._sqlite_runtime.store.save_id
        self.assertEqual(
            receipt_key,
            canonical(["newbie-v3-sign-v1", save_id, 1]).decode("ascii"),
        )
        provenance = fx.plan._settings_store.backend.receipt_provenance(receipt_key)
        self.assertEqual(provenance["origin"], "mutation")
        self.assertEqual(
            provenance["source"], ("role", after["frontier"]["role"]),
        )
        self.assertGreater(source_seq, 0)
        self.assertEqual(
            result_payload,
            canonical({"items": response["reward_list"]}),
        )
        self.assertEqual(self._provider(frames)["newbie_sign"]["now_sign_times"], 1)
        owned_after = self._owned_hero_ids(after["own"])
        actual_reward = response["reward_list"][0]
        if actual_reward["id"] == hero_id:
            self.assertNotIn(hero_id, owned_before)
            self.assertIn(hero_id, owned_after)
            self.assertEqual(after["own"], expected_first_acquisition.own)
            self.assertEqual(after["profile"], expected_profile)
        else:
            self.assertEqual(actual_reward["id"], fragment_id)
            self.assertEqual(actual_reward["num"], 18)
            self.assertEqual(
                self._asset_amount(after["material_inventory"], "material_list", fragment_id),
                self._asset_amount(before["material_inventory"], "material_list", fragment_id) + 18,
            )
        self.assertEqual(after["profile"]["sign"], signature)
        self.assertEqual(after["profile"]["heroes"], [])
        self.assertEqual(after["summary"]["receipts"], before["summary"]["receipts"] + 1)

        # First hero ownership can make the real home-recovery baseline
        # eligible. Let the normal authenticated observer record that baseline
        # before measuring the repeated claim's zero-write behavior.
        fx.reconnect()
        maintenance = fx.state_summary()
        self.assertEqual(
            maintenance["frontier"]["role"], after["frontier"]["role"] + 1,
        )
        maintenance_row = next(fx.plan._settings_store.backend.read_history(
            fx.plan._settings_store.backend.heads["role"],
            after["frontier"]["role"],
            1,
        ))
        self.assertEqual(maintenance_row["kind"], "canteen_recovery")
        self.assertEqual(maintenance_row["request"], {"mode": "observe"})
        self.assertEqual(maintenance["own"], after["own"])
        self.assertEqual(maintenance["profile"], after["profile"])
        self.assertEqual(
            len([row for row in maintenance["receipts"]
                 if row[1] == "newbie_v3_sign"]),
            1,
        )
        stable = maintenance
        duplicate, duplicate_frames, _ = fx.call(59012, {})
        self.assertEqual(duplicate["result"], 2)
        self.assertEqual(duplicate.get("reward_list", []), [])
        self.assertNotIn(17023, [row.command for row in duplicate_frames])
        duplicate_after = fx.state_summary()
        changed = {
            key: (stable[key], duplicate_after[key])
            for key in stable if stable[key] != duplicate_after[key]
        }
        backend = fx.plan._settings_store.backend
        role_head = backend.heads["role"]
        latest_role = next(backend.read_history(
            role_head, role_head.count - 1, 1,
        ))
        self.assertEqual(changed, {}, repr({
            key: (stable[key], duplicate_after[key])
            for key in ("summary", "settings_revision", "commit_id", "frontier")
            if stable[key] != duplicate_after[key]
        }) + " latest_role=" + repr(latest_role))
        self.assertIn(59011, [row.command for row in duplicate_frames])
        fx.cold()
        self.assertEqual(fx.state_summary(), stable)
        self.assertEqual(self._provider()["newbie_sign"]["now_sign_times"], 1)
        for kind, ids in earned_targets.items():
            view = fx.plan._sqlite_runtime.store.index_set('role-target:' + kind)
            self.assertTrue(all(ident in view for ident in ids), kind)

    def test_progress_and_level_qualification_fail_read_only_at_real_level_eleven(self):
        fx = self.fx
        fx.open()
        runtime = fx.plan._sqlite_runtime
        role_owner = runtime.role_state["task_projector"]
        published_owner = runtime.task_state["projector"]
        self.assertEqual(role_owner.user_level, 11)
        self.assertEqual(published_owner.user_level, 11)
        claimed_main = [
            ident for ident in data.MAIN_TASK_IDS
            if role_owner.tasks[ident]["complete_flag"] == 1
        ]
        self.assertEqual(claimed_main, [])
        ready_main = [
            ident for ident in data.MAIN_TASK_IDS
            if role_owner.tasks[ident]["complete_flag"] == 0
            and role_owner.tasks[ident]["progress"] >= course_tasks.TASK_RULES[ident][1]
        ]
        self.assertEqual(ready_main, [])
        before = fx.state_summary()
        for command, body in ((59004, {"level": 20}), (59004, {"level": 60}),
                              (59014, {"id": 1})):
            with self.subTest(command=command, body=body):
                rejected, frames, _ = fx.call(command, body)
                self.assertEqual(rejected["result"], 2)
                self.assertEqual(fx.state_summary(), before)
                self.assertNotIn(17023, [row.command for row in frames])

    def test_fourteen_real_game_days_claim_fourteen_slots_and_cold_rebuild(self):
        fx = self.fx
        fx.open()
        first_day = claims.day(fx.auth.NOW)
        for slot in range(1, 15):
            with self.subTest(slot=slot):
                fx.auth.NOW = _NOW + (slot - 1) * 86400
                self.assertEqual(claims.day(fx.auth.NOW), first_day + slot - 1)
                if slot > 1:
                    fx.reconnect()
                before = fx.state_summary()
                configured = data.get_sign_reward(slot)
                hero_id = configured[0]["id"]
                owned_before = self._owned_hero_ids(before["own"])
                expected = configured
                fragment_id = hero_fragments.HERO_FRAGMENT_RULES.get(
                    hero_id, (None, None, None, None),
                )[2]
                if hero_id in data.SIGN_HERO_ITEM_IDS and hero_id in owned_before:
                    self.assertIsNotNone(fragment_id)
                    expected = [{"id": fragment_id, "num": 18}]

                response, frames, _ = fx.call(59012, {})
                self.assertEqual(response["result"], 0)
                self.assertEqual(response["reward_list"], expected)
                commands = [row.command for row in frames]
                self.assertLess(commands.index(17023), commands.index(59013))
                self.assertLess(commands.index(59013), commands.index(59011))
                provider = self._decoded(frames, 59011, "p59_pb.sc_59011")
                self.assertEqual(provider["newbie_sign"]["now_sign_times"], slot)
                self.assertEqual(
                    provider["newbie_sign"]["last_sign_timestamp"], fx.auth.NOW,
                )

                after = fx.state_summary()
                receipt_key = canonical([
                    "newbie-v3-sign-v1",
                    fx.plan._sqlite_runtime.store.save_id,
                    slot,
                ]).decode("ascii")
                receipt = fx.plan._settings_store.backend.receipt(receipt_key)
                self.assertIsNotNone(receipt)
                self.assertEqual(receipt["family"], "newbie_v3_sign")
                self.assertEqual(receipt["result"], {"items": response["reward_list"]})
                self.assertEqual(after["summary"]["receipts"],
                                 before["summary"]["receipts"] + 1)

        stable = fx.state_summary()
        sign_receipts = [row for row in stable["receipts"]
                         if row[1] == "newbie_v3_sign"]
        self.assertEqual(len(sign_receipts), 14)
        backend_type = type(fx.plan._settings_store.backend)
        original_read_history = backend_type.read_history
        history_reads = []

        def bounded_read_history(store, head, offset, limit):
            history_reads.append((head.stream, offset, limit, head.count))
            self.assertEqual(limit, 1)
            self.assertEqual(offset, head.count - 1)
            return original_read_history(store, head, offset, limit)

        with (
            patch.object(backend_type, "read_history", new=bounded_read_history),
            patch.object(HistoryView, "__iter__",
                         side_effect=AssertionError("cold newbie SQL history scan")),
        ):
            fx.cold()
        self.assertEqual(fx.state_summary(), stable)
        self.assertLessEqual(len(history_reads), 3, history_reads)
        metrics = fx.plan._settings_store.backend.metrics
        self.assertLessEqual(metrics["history_rows_read"], 3)
        self.assertEqual(metrics["records_written"], 0)
        self.assertEqual(self._provider()["newbie_sign"]["now_sign_times"], 14)

        reconstruction = self.namespace["verify_reconstruction"](
            fx.plan._settings_store.backend,
        )
        self.assertGreaterEqual(reconstruction["commits"], 15)

    def test_policy10_keeps_legacy_59001_and_59002_path(self):
        legacy = _borrow_policy10_fixture(self)
        commands = [row.command for row in legacy.init_frames]
        self.assertIn(59001, commands)
        self.assertNotIn(59011, commands)
        response, _frames, _ = legacy.call(59002, {})
        self.assertEqual(response["result"], 0)

    def test_skip_adoption_body_frame_and_sql_failures_are_atomic(self):
        allowed = (InitializationError, CodecError, FramingError, StoreError)
        for kind in ("codec", "frame", "sql"):
            with self.subTest(failure=kind):
                fx, _namespace = self._make_fixture(f"adoption-{kind}")
                before = fx.state_summary()
                with self._fault(fx, kind, initialization_reply=True):
                    with self.assertRaises(allowed):
                        fx.open()
                self.assertEqual(fx.state_summary(), before)

    def test_sign_claim_body_frame_and_sql_failures_are_atomic(self):
        allowed = (InitializationError, CodecError, FramingError, StoreError)
        for kind in ("codec", "frame", "sql"):
            with self.subTest(failure=kind):
                fx, _namespace = self._make_fixture(f"claim-{kind}")
                fx.open()
                before = fx.state_summary()
                response = None
                raised = None
                try:
                    with self._fault(fx, kind):
                        try:
                            response, _frames, _ = fx.call(59012, {})
                        except allowed as error:
                            raised = error
                    if response is not None:
                        self.assertEqual(response["result"], 2)
                    else:
                        self.assertIsNotNone(raised)
                    self.assertEqual(fx.state_summary(), before)
                finally:
                    if fx.game is not None:
                        fx.game.close()
                        fx.game = None

