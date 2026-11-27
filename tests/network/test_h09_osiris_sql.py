"""Osiris natural RPC, type86 leases, synthetic reports and SQLite receipts.

This suite reuses the generated disposable policy10 account. Battle outcomes
are valid synthetic opcode-132 ModeReports delivered to the real
BattleEndpoint; this is SQL/RPC integration evidence, not native gameplay.
"""
from collections import Counter
from copy import deepcopy
from itertools import count
import inspect
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h07_account_snapshot as account
from v5_server.business import h08_activity_point_rewards as point_owner
from v5_server.business import h09_osiris as engine
from v5_server.business import h09_osiris_data as data
from v5_server.business import h09_osiris_projector as mode
from v5_server.business import h09_osiris_seed as seed
from v5_server.business import h09_osiris_shared_progress as shared_tasks
from v5_server.business.h07_gear_rpc import ReplayCheckpoint
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h08_battle_session import BattleSessionError, BattleSessions
from v5_server.business.h09_history import HistoryView
from v5_server.business.h09_sqlite_store import StoreError, canonical
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_wire import AppFrame
from v5_server.network.codec import CodecError
from v5_server.network.framing import (
    ClientFrame,
    FramingError,
    decode_client_frame,
    decode_server_frame,
    encode_client_frame,
    encode_server_frame,
)


TRIAL_IDS = (102003, 108904, 108408)
NORMAL_STAGE_IDS = tuple(sorted(
    ident for ident, row in data.NATIVE_STAGES.items()
    if row["rank_activity"] == 0
))
SANDBOX_STAGE_IDS = tuple(sorted(
    ident for ident, row in data.NATIVE_STAGES.items()
    if row["rank_activity"] == 1
))
POINT_IDS = tuple(sorted(data.POINT_REWARDS))


def _varint(value):
    encoded = bytearray()
    while value >= 0x80:
        encoded.append((value & 0x7F) | 0x80)
        value >>= 7
    encoded.append(value)
    return bytes(encoded)


def _varint_field(number, value):
    return _varint(number << 3) + _varint(value)


def _bytes_field(number, value):
    return _varint((number << 3) | 2) + _varint(len(value)) + value


def _mode_report_body(session, *, outcome=1, elapsed_ms=120000,
                      stat_values=None, battle_id=None, player_id=None):
    stat_ids = tuple(range(93, 101))
    values = tuple(100 for _ in stat_ids) if stat_values is None else tuple(stat_values)
    packed_ids = b"".join(_varint(value) for value in stat_ids)
    packed_values = b"".join(_varint(value) for value in values)
    nested = _varint_field(2, elapsed_ms)
    nested += _varint_field(3, 0)
    nested += _bytes_field(14, packed_ids)
    nested += _bytes_field(15, packed_values)
    nested += _varint_field(11, 1)
    return (
        _varint_field(1, session.battle_id if battle_id is None else battle_id)
        + _varint_field(2, session.player_id if player_id is None else player_id)
        + _varint_field(3, outcome)
        + _bytes_field(4, nested)
    )


class OsirisSqlTests(TestCase):
    def setUp(self):
        self.fx = _borrow_policy10_fixture(self)
        self._battle_ids = count(2**40)
        self._attach_battle_runtime()
        self.assertIn(10201, [row.command for row in self.fx.init_frames])
        self.assertEqual(self.fx.game._last_request_index, 0)

    def _attach_battle_runtime(self):
        self.fx.plan._battle_sessions = BattleSessions(
            lambda owner: owner is self.fx.game,
            id_factory=lambda: next(self._battle_ids),
        )
        self.fx.plan._battle_udp_port = 32100
        self.endpoint = BattleEndpoint(self.fx.plan._battle_sessions)

    def _reconnect(self):
        self.fx.reconnect()
        self._attach_battle_runtime()

    def _cold(self):
        self.fx.cold()
        self._attach_battle_runtime()

    def _call(self, command, request, *, server_index=None, raw_body=None):
        package = command // 1000
        self.fx.index += 1
        body = (self.fx.plan._codec.encode(f"p{package}_pb.cs_{command}", request)
                if raw_body is None else raw_body)
        acknowledged = (self.fx.game._highest_server_index
                        if server_index is None else server_index)
        frame = ClientFrame(command, self.fx.index, acknowledged, body, 8)
        frame = decode_client_frame(encode_client_frame(frame))
        frames = self.fx.handle(frame)
        self.fx.game.responses_sent(frames)
        for outbound in frames:
            self.assertEqual(decode_server_frame(encode_server_frame(outbound)), outbound)
        response_frame = next(row for row in frames if row.command == command + 1)
        response = self.fx.plan._codec.decode(
            f"p{package}_pb.sc_{command + 1}", response_frame.body,
        )
        return response, frames, frame

    @staticmethod
    def _notification(frames, command, codec, message):
        row = next((item for item in frames if item.command == command), None)
        if row is None:
            raise AssertionError(
                f"missing notification {command}; got {[item.command for item in frames]}"
            )
        return codec.decode(message, row.body)

    def _player_id(self):
        return self.fx.game._base._broker._config.user_id

    def _common(self, stage_id, *, activity_id=None, battle_type=86,
                heroes=None, dest=None, opts=None):
        refs = TRIAL_IDS if heroes is None else tuple(heroes)
        return {
            "type": battle_type,
            "dest": stage_id if dest is None else dest,
            "activity_id": engine.ACTIVITY_ID if activity_id is None else activity_id,
            "battle_times": 1,
            "index": 0,
            "battle_vs": 305,
            "cooperate_unique_skill_id": 0,
            "cooperate_unique_skill_level": 1,
            "hero_list": [
                {"hero_id": ident, "hero_type": 2, "owner_id": 0}
                for ident in refs
            ],
            "mimir_info": [{"mimir_id": 0, "hero_id": 0}],
            "opts": [] if opts is None else deepcopy(opts),
        }

    def _enter(self, stage_id, *, common=None):
        body = {
            "common_info": self._common(stage_id) if common is None else common,
            "is_restarted_battle": 0,
        }
        response, frames, request = self._call(54030, body)
        self.assertEqual(request.command, 54030)
        self.assertEqual(response["result"], 0)
        commands = [row.command for row in frames]
        self.assertTrue({54031, 54003, 54007} <= set(commands))
        self.assertNotIn(24051, commands)
        session = self.fx.plan._battle_sessions.current()
        self.assertIsNotNone(session)
        self.assertEqual(session.mode, "osiris")
        self.assertEqual(session.stage_id, stage_id)
        self.assertEqual(session.wire_dest, stage_id)
        self.assertEqual(session.hero_ids, TRIAL_IDS)
        self.assertEqual(session.battle_times, 1)
        self.assertLess(session.battle_id, 2**52)
        start = self._notification(
            frames, 54007, self.fx.plan._codec, "p54_pb.sc_54007",
        )["battle_start"]
        self.assertEqual(start["result"], 0)
        self.assertEqual(int(start["battle_id"]), session.battle_id)
        self.assertEqual(int(start["battle_server_port"]), 32100)
        player = self._notification(
            frames, 54003, self.fx.plan._codec, "p54_pb.sc_54003",
        )
        player_info = player["player_info"]
        battle_info = player_info["player_battle_info"]
        self.assertEqual(player_info["player_id"], session.player_id)
        self.assertEqual([row["hero_base_info"]["id"] for row in battle_info["hero_list"]],
                         list(TRIAL_IDS))
        self.assertEqual([
            data.NATIVE_HEROES[ident]["hero_id"] for ident in TRIAL_IDS
        ], [1020, 1089, 1084])
        self.assertEqual([
            data.NATIVE_HEROES[ident]["charactor_type"] for ident in TRIAL_IDS
        ], [1, 2, 2])
        self.assertEqual(
            [row["hero_base_info"]["level"] for row in battle_info["hero_list"]],
            [data.TRIAL_DATA["standard"][str(ident)]["hero_lv"] for ident in TRIAL_IDS],
        )
        projector = self._projector()
        self.assertIsNotNone(projector)
        pending = projector.private_state_dto()["pending"]
        self.assertEqual(pending["bid"], session.battle_id)
        self.assertEqual(pending["real_stage_id"], stage_id)
        self.assertEqual(pending["hero_refs"], [
            {"hero_id": ident, "hero_type": 2} for ident in TRIAL_IDS
        ])
        return session, frames

    def _ready(self, session, *, key=None, peer=None,
               player_id=None, battle_id=None):
        key = ("osiris-synthetic-peer", session.battle_id) if key is None else key
        peer = SimpleNamespace(ready=False) if peer is None else peer
        body = (_varint_field(1, session.player_id if player_id is None else player_id)
                + _varint_field(2, session.battle_id if battle_id is None else battle_id))
        replies = self.endpoint._application(
            key, peer, AppFrame(1, 130, body, rpc_id=1),
        )
        self.assertTrue(any(row.opcode == 125 for row in replies))
        self.assertTrue(peer.ready)
        return key, peer

    def _report(self, session, *, key, peer, outcome=1, elapsed_ms=120000,
                stat_values=None, battle_id=None, player_id=None):
        body = _mode_report_body(
            session, outcome=outcome, elapsed_ms=elapsed_ms,
            stat_values=stat_values, battle_id=battle_id, player_id=player_id,
        )
        replies = self.endpoint._application(
            key, peer, AppFrame(1, 132, body, rpc_id=2),
        )
        self.assertTrue(any(row.opcode == 134 for row in replies))
        self.assertIsNotNone(session.report)
        self.assertEqual(session.report.outcome, outcome)
        self.assertEqual(session.report.stat_ids, tuple(range(93, 101)))
        return session.report

    def _settle(self, session):
        return self._call(54032, {"battle_id": session.battle_id})

    def _projector(self):
        return self.fx.plan._sqlite_runtime.role_state.get("gear_projectors", {}).get(
            mode.REPLAY_KEY,
        )

    def _osiris_state(self):
        projector = self._projector()
        if projector is None:
            return None
        return projector.private_state_dto()

    @staticmethod
    def _task_rows(owner):
        if owner is None:
            return None
        ids = shared_tasks.OSIRIS_TASK_IDS
        return {ident: deepcopy(owner.tasks[ident]) for ident in ids if ident in owner.tasks}

    def _role_values(self):
        from v5_server.business.h07_gear_rpc import preview_values_with_balances

        settings = self.fx.plan._settings_store.snapshot()
        now = self.fx.plan._now()
        values = self.fx.plan._role_replay_values(settings, now)
        _day, _days, balances, sources = self.fx.plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        overlays, private = {}, {mode.REPLAY_KEY: None}
        values = preview_values_with_balances(values, balances, sources)
        own, _balances, _sources, _rewards = self.fx.plan._role_projection(
            now, settings, balances, sources, provider_overlays=overlays,
            provider_commands={68171, 11001, 12009, 13009, 14009, 15009,
                              17007, 17009, 32009, 46011, 60201},
            private_projectors=private,
        )
        values.update(overlays)
        values[14009] = own
        return values

    def _wallet(self):
        return deepcopy(self.fx._wallet_balances())

    def _point_receipts(self):
        return self.fx.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,family,input_sha256,source_seq,origin,result_payload "
            "FROM claim_receipts WHERE family='osiris_point' ORDER BY receipt_key",
        ).fetchall()

    def _profile(self):
        return deepcopy(self._role_values().get(32009))

    def _snapshot(self):
        runtime = self.fx.plan._sqlite_runtime
        settings = self.fx.plan._settings_store.snapshot()
        store = runtime.store
        points = runtime.role_state.get("gear_projectors", {}).get(
            point_owner.REPLAY_KEY,
        )
        return {
            "summary": self.fx.auth.summary(self.fx.plan),
            "settings_revision": settings["revision"],
            "role_transaction_count": len(settings["role_transactions"]),
            "commit_id": store.commit_id,
            "frontier": {name: head.count for name, head in store.heads.items()},
            "osiris_state": deepcopy(self._osiris_state()),
            "point_provider": None if points is None else deepcopy(points._provider),
            "wallet": self._wallet(),
            "point_receipts": self._point_receipts(),
            "profile": self._profile(),
            "role_tasks": self._task_rows(runtime.role_state.get("task_projector")),
            "published_tasks": self._task_rows(runtime.task_state.get("projector")),
        }

    def _enter_report_settle(self, stage_id, *, outcome=1, elapsed_ms=120000,
                             stat_values=None):
        session, _frames = self._enter(stage_id)
        key, peer = self._ready(session)
        self._report(session, key=key, peer=peer, outcome=outcome,
                     elapsed_ms=elapsed_ms, stat_values=stat_values)
        response, frames, _request = self._settle(session)
        self.assertEqual(response["result"], 0)
        return session, frames

    def _clear_stage(self, stage_id, *, outcome=1, elapsed_ms=120000,
                     stat_values=None):
        before_state = deepcopy(self._osiris_state())
        was_first = before_state is None or str(stage_id) not in before_state["stages"]
        before_point = 0 if before_state is None else engine.point_payload(before_state)["point"]
        before_chapters = (set() if before_state is None
                           else set(engine.render(before_state)["pass_chapters"]))
        session, frames = self._enter_report_settle(
            stage_id, outcome=outcome, elapsed_ms=elapsed_ms,
            stat_values=stat_values,
        )
        result = self._notification(
            frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        self.assertEqual(result["result"], outcome)
        self.assertEqual(result["dest"], stage_id)
        self.assertEqual(result.get("all_drop_list", []), [])
        self.assertEqual(result["hero_id_list"], list(TRIAL_IDS))
        commands = [row.command for row in frames]
        after_state = self._osiris_state()
        if outcome == 1:
            self.assertIn(68177, commands)
            self.assertEqual(commands.count(68173), int(was_first))
            current = {
                "stage_id": stage_id,
                "pass_time": elapsed_ms,
                "point": after_state["recent_report"]["score"],
            }
            self.assertEqual(self._notification(
                frames, 68177, self.fx.plan._codec, "p68_pb.sc_68177",
            )["pass_stage"], current)
            new_chapters = sorted(
                set(engine.render(after_state)["pass_chapters"]) - before_chapters,
            )
            self.assertEqual(commands.count(68175), int(bool(new_chapters)))
            if new_chapters:
                self.assertEqual(self._notification(
                    frames, 68175, self.fx.plan._codec, "p68_pb.sc_68175",
                )["pass_chapters"], new_chapters)
            point_changed = engine.point_payload(after_state)["point"] != before_point
            self.assertEqual(commands.count(60105), int(point_changed))
            self.assertEqual(commands.count(60201), int(point_changed))
        else:
            for command in (68173, 68175, 68177, 60105, 60201):
                self.assertNotIn(command, commands)
        return session, frames, result

    @staticmethod
    def _natural_order(stage_ids):
        known = set()
        remaining = set(stage_ids)
        ordered = []
        while remaining:
            ready = sorted(
                stage_id for stage_id in remaining
                if data.NATIVE_STAGES[stage_id]["pre_stage"] == 0
                or data.NATIVE_STAGES[stage_id]["pre_stage"] in known
            )
            if not ready:
                raise AssertionError(f"Osiris stage graph stalled: {sorted(remaining)}")
            stage_id = ready[0]
            ordered.append(stage_id)
            known.add(stage_id)
            remaining.remove(stage_id)
        return ordered

    def _assert_task_owners(self, baseline_limited, baseline_resident, user_level):
        runtime = self.fx.plan._sqlite_runtime
        role = self._task_rows(runtime.role_state.get("task_projector"))
        published = self._task_rows(runtime.task_state.get("projector"))
        self.assertIsNotNone(role)
        self.assertIsNotNone(published)
        self.assertEqual(role, published)
        role_ids = set(role)
        self.assertEqual(role_ids & shared_tasks.LIMITED_TASK_IDS, baseline_limited)
        resident_ids = role_ids & shared_tasks.RESIDENT_TASK_IDS
        if user_level < 30:
            self.assertFalse(resident_ids - baseline_resident)
        else:
            self.assertEqual(resident_ids, set(shared_tasks.RESIDENT_TASK_IDS))
        return role

    def _assert_rejected_without_mutation(self, command, request):
        before = self._snapshot()
        response, frames, _frame = self._call(command, request)
        self.assertEqual(response["result"], 2)
        self.assertEqual([row.command for row in frames], [command + 1])
        self.assertEqual(self._snapshot(), before)
        return frames

    def _assert_entry_rejected(self, common):
        before = self._snapshot()
        response, frames, _request = self._call(54030, {
            "common_info": common,
            "is_restarted_battle": 0,
        })
        self.assertEqual(response["result"], 2)
        self.assertEqual([row.command for row in frames], [54031])
        self.assertEqual(self._snapshot(), before)
        current = self.fx.plan._battle_sessions.current()
        self.assertTrue(current is None or current.settled)

    def test_natural_smoke_entry_win_and_point_one_claim(self):
        initial_values = self._role_values()
        initial_own = deepcopy(initial_values[14009])
        initial_wallet = self._wallet()
        initial_state = self._osiris_state()
        self.assertIn(68171, [row.command for row in self.fx.init_frames])
        self.assertIn(60201, [row.command for row in self.fx.init_frames])
        initial_68171 = self._notification(
            self.fx.init_frames, 68171, self.fx.plan._codec, "p68_pb.sc_68171",
        )
        self.assertEqual(initial_68171.get("pass_stages", []), [])
        self.assertEqual(initial_68171.get("pass_chapters", []), [])
        self.assertIsNone(initial_state)

        session, _frames = self._enter(5260131)
        key, peer = self._ready(session)
        self._report(session, key=key, peer=peer, outcome=1, elapsed_ms=120000)
        response, frames, _request = self._settle(session)
        self.assertEqual(response["result"], 0)
        result = self._notification(
            frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        self.assertEqual(result["result"], 1)
        self.assertEqual(result.get("all_drop_list", []), [])
        self.assertIn(68173, [row.command for row in frames])
        self.assertIn(68177, [row.command for row in frames])
        self.assertIn(60105, [row.command for row in frames])
        self.assertIn(60201, [row.command for row in frames])
        self.assertNotIn(68175, [row.command for row in frames])
        state = self._osiris_state()
        self.assertEqual(sorted(int(key) for key in state["stages"]), [5260131])
        self.assertEqual(state["revision"], 2)
        self.assertEqual(state["pending"], None)
        self.assertEqual(engine.point_payload(state), {
            "activity_id": engine.ACTIVITY_ID, "point": 1, "reward_list": [],
        })
        self.assertEqual(self._wallet(), initial_wallet)
        self.assertEqual(self._role_values()[14009], initial_own)

        reward_id = 32380101
        claimed, claim_frames, _request = self._call(60054, {
            "point_reward_id_list": [reward_id],
        })
        expected = [
            {"id": item, "num": amount}
            for item, amount in data.POINT_REWARDS[reward_id]["reward_item_list"]
        ]
        expected.sort(key=lambda row: row["id"])
        self.assertEqual(claimed, {"result": 0, "reward_list": expected})
        self.assertEqual([row.command for row in claim_frames].count(60055), 1)
        self.assertIn(60107, [row.command for row in claim_frames])
        self.assertEqual(len(self._point_receipts()), 1)
        claimed_state = self._osiris_state()
        self.assertEqual(claimed_state["claimed_points"], [reward_id])
        self.assertEqual(engine.point_payload(claimed_state)["point"], 1)
        before_duplicate = self._snapshot()
        duplicate, duplicate_frames, _request = self._call(60054, {
            "point_reward_id_list": [reward_id],
        })
        self.assertEqual(duplicate["result"], 2)
        self.assertEqual([row.command for row in duplicate_frames], [60055])
        self.assertEqual(self._snapshot(), before_duplicate)

    def test_natural_18_normal_6_sandbox_points_profile_tasks_and_cold(self):
        initial_values = self._role_values()
        initial_wallet = self._wallet()
        initial_own = deepcopy(initial_values[14009])
        initial_user = deepcopy(initial_values[12009])
        initial_60201 = deepcopy(initial_values.get(60201))
        initial_profile = deepcopy(initial_values[32009])
        initial_tasks = self._task_rows(
            self.fx.plan._sqlite_runtime.role_state.get("task_projector"),
        ) or {}
        baseline_limited = set(initial_tasks) & shared_tasks.LIMITED_TASK_IDS
        baseline_resident = set(initial_tasks) & shared_tasks.RESIDENT_TASK_IDS
        user_level = initial_values[12009]["user_level"]
        now = self.fx.plan._now()
        limited = shared_tasks.limited_context(
            initial_values.get(11001, {"activity_list": []}), now,
        )
        self.assertFalse(limited, "fixture parent 331001 must be missing or closed")
        ash_row = initial_60201
        if type(ash_row) is dict and ash_row.get("activity_id") != 3639701:
            ash_row = next((deepcopy(row) for row in ash_row.get("activity_list", [])
                            if type(row) is dict and row.get("activity_id") == 3639701), None)
        self.assertIsNotNone(ash_row, "fixture must include Ash activity 3639701 points")

        self.assertEqual(set(NORMAL_STAGE_IDS), {
            stage_id for stage_id, row in data.NATIVE_STAGES.items()
            if row["rank_activity"] == 0
        })
        self.assertEqual(len(NORMAL_STAGE_IDS), 18)
        self.assertEqual(len(SANDBOX_STAGE_IDS), 6)
        self.assertEqual(len(POINT_IDS), 18)
        self.assertIn(68171, [row.command for row in self.fx.init_frames])
        self.assertIn(60201, [row.command for row in self.fx.init_frames])

        normal_order = self._natural_order(NORMAL_STAGE_IDS)
        self.assertEqual(set(normal_order), set(NORMAL_STAGE_IDS))
        for stage_id in normal_order:
            before_state = self._osiris_state()
            before_chapters = (set() if before_state is None
                               else set(engine.render(before_state)["pass_chapters"]))
            before_count = 0 if before_state is None else len(before_state["stages"])
            before_wallet = self._wallet()
            _session, frames, _result = self._clear_stage(
                stage_id, outcome=1, elapsed_ms=120000,
            )
            commands = [row.command for row in frames]
            self.assertIn(68173, commands)
            self.assertIn(68177, commands)
            self.assertIn(60105, commands)
            self.assertIn(60201, commands)
            self.assertEqual(commands.count(68173), 1)
            self.assertEqual(commands.count(68177), 1)
            after_state = self._osiris_state()
            self.assertEqual(len(after_state["stages"]), before_count + 1)
            self.assertEqual(engine.point_payload(after_state)["point"], before_count + 1)
            current_record = {
                "stage_id": stage_id, "pass_time": 120000, "point": 0,
            }
            self.assertEqual(self._notification(
                frames, 68177, self.fx.plan._codec, "p68_pb.sc_68177",
            )["pass_stage"], current_record)
            first_notice = self._notification(
                frames, 68173, self.fx.plan._codec, "p68_pb.sc_68173",
            )
            self.assertEqual(first_notice["pass_stages"], [current_record])
            expected_chapters = sorted(
                set(engine.render(after_state)["pass_chapters"]) - before_chapters,
            )
            chapter_notes = [row for row in frames if row.command == 68175]
            if expected_chapters:
                self.assertEqual(len(chapter_notes), 1)
                self.assertEqual(self._notification(
                    frames, 68175, self.fx.plan._codec, "p68_pb.sc_68175",
                )["pass_chapters"], expected_chapters)
            else:
                self.assertEqual(chapter_notes, [])
            score = self._notification(
                frames, 60105, self.fx.plan._codec, "p60_pb.sc_60105",
            )
            self.assertEqual(score["score_info_list"], [{
                "key": engine.ACTIVITY_ID, "score": before_count + 1,
            }])
            points_note = self._notification(
                frames, 60201, self.fx.plan._codec, "p60_pb.sc_60201",
            )
            self.assertEqual(points_note, {
                "activity_id": engine.ACTIVITY_ID,
                "point": before_count + 1,
            })
            self.assertEqual(self._wallet(), before_wallet)

        state = self._osiris_state()
        self.assertEqual(len(state["stages"]), 18)
        self.assertEqual(engine.point_payload(state)["point"], 18)
        self.assertEqual(state["origin"], "fresh")
        self.assertEqual(state["claimed_points"], [])
        self.assertEqual(len(engine.render(state)["pass_chapters"]), 6)

        # A normal replay is still a win notification, but never a first-clear
        # or another unique point and never repeats 68173/60105/60201.
        _session, replay_frames, _result = self._clear_stage(
            normal_order[0], outcome=1, elapsed_ms=110000,
        )
        replay_commands = [row.command for row in replay_frames]
        self.assertIn(68177, replay_commands)
        self.assertNotIn(68173, replay_commands)
        self.assertNotIn(68175, replay_commands)
        self.assertNotIn(60105, replay_commands)
        self.assertNotIn(60201, replay_commands)
        after_replay = self._osiris_state()
        self.assertEqual(after_replay["stages"][str(normal_order[0])], {
            "stage_id": normal_order[0], "pass_time": 110000, "point": 0,
        })
        self.assertEqual(engine.point_payload(after_replay)["point"], 18)
        self.assertEqual(self._wallet(), initial_wallet)

        sandbox_first = SANDBOX_STAGE_IDS[0]
        _session, frames, _result = self._clear_stage(
            sandbox_first, outcome=1, elapsed_ms=100000,
        )
        stage_score = 800000 + (120000 - 100000) * 5
        record = self._osiris_state()["stages"][str(sandbox_first)]
        self.assertEqual(record, {
            "stage_id": sandbox_first, "pass_time": 100000, "point": stage_score,
        })
        self.assertEqual(self._notification(
            frames, 68177, self.fx.plan._codec, "p68_pb.sc_68177",
        )["pass_stage"], record)
        _session, lower_frames, _result = self._clear_stage(
            sandbox_first, outcome=1, elapsed_ms=150000,
        )
        self.assertEqual(self._osiris_state()["recent_report"]["score"], 800000)
        self.assertEqual(self._osiris_state()["recent_report"]["best_score"], stage_score)
        self.assertEqual(self._osiris_state()["stages"][str(sandbox_first)], record)
        self.assertEqual(self._notification(
            lower_frames, 68177, self.fx.plan._codec, "p68_pb.sc_68177",
        )["pass_stage"], {
            "stage_id": sandbox_first, "pass_time": 150000, "point": 800000,
        })

        # The private score floor is 800000. A zero-duration synthetic report
        # is accepted for Osiris and a later equal-floor run refreshes pass_time.
        sandbox_zero = SANDBOX_STAGE_IDS[1]
        _session, zero_frames, _result = self._clear_stage(
            sandbox_zero, outcome=1, elapsed_ms=0,
        )
        zero_record = self._osiris_state()["stages"][str(sandbox_zero)]
        self.assertEqual(zero_record, {
            "stage_id": sandbox_zero, "pass_time": 0, "point": 800000,
        })
        self.assertEqual(self._osiris_state()["recent_report"]["score"], 800000)
        self.assertEqual(self._notification(
            zero_frames, 68177, self.fx.plan._codec, "p68_pb.sc_68177",
        )["pass_stage"], zero_record)
        _session, tie_frames, _result = self._clear_stage(
            sandbox_zero, outcome=1, elapsed_ms=150000,
        )
        self.assertEqual(self._osiris_state()["stages"][str(sandbox_zero)], {
            "stage_id": sandbox_zero, "pass_time": 150000, "point": 800000,
        })
        self.assertEqual(self._osiris_state()["recent_report"]["best_score"], 800000)
        self.assertEqual(self._notification(
            tie_frames, 68177, self.fx.plan._codec, "p68_pb.sc_68177",
        )["pass_stage"], {
            "stage_id": sandbox_zero, "pass_time": 150000, "point": 800000,
        })

        for stage_id in SANDBOX_STAGE_IDS[2:]:
            self._clear_stage(stage_id, outcome=1, elapsed_ms=120000)
        final_state = self._osiris_state()
        self.assertEqual(len(final_state["stages"]), 24)
        self.assertEqual(engine.point_payload(final_state)["point"], 18)
        self.assertEqual(self._wallet(), initial_wallet)
        task_rows = self._assert_task_owners(
            baseline_limited, baseline_resident, user_level,
        )
        if not limited:
            self.assertEqual(set(task_rows) & shared_tasks.LIMITED_TASK_IDS,
                             baseline_limited)
        self.assertEqual(self._role_values()[14009], initial_own)
        self.assertEqual(self._role_values()[12009], initial_user)
        self.assertEqual(self._role_values().get(60201), initial_60201)
        self.assertEqual(ash_row["activity_id"], 3639701)

        expected_totals = Counter()
        for row in data.POINT_REWARDS.values():
            for item_id, amount in row["reward_item_list"]:
                expected_totals[item_id] += amount
        expected_rewards = [
            {"id": item_id, "num": expected_totals[item_id]}
            for item_id in sorted(expected_totals)
        ]
        expected_wallet_totals = {
            item_id: amount for item_id, amount in expected_totals.items()
            if item_id != 7020
        }
        before_claim_wallet = self._wallet()
        claim, claim_frames, _request = self._call(60054, {
            "point_reward_id_list": list(POINT_IDS),
        })
        self.assertEqual(claim, {"result": 0, "reward_list": expected_rewards})
        self.assertIn(60107, [row.command for row in claim_frames])
        self.assertIn(17023, [row.command for row in claim_frames])
        claimed_state = self._osiris_state()
        self.assertEqual(claimed_state["claimed_points"], list(POINT_IDS))
        self.assertEqual(engine.point_payload(claimed_state)["point"], 18)
        self.assertEqual(len(self._point_receipts()), 18)
        save_id = claimed_state["save_id"]
        expected_keys = {
            canonical(["osiris-point-v1", save_id, ident]).decode("ascii")
            for ident in POINT_IDS
        }
        self.assertEqual({row[0] for row in self._point_receipts()}, expected_keys)
        self.assertEqual(self._wallet(), {
            **before_claim_wallet,
            **{item_id: before_claim_wallet.get(item_id, 0) + amount
               for item_id, amount in expected_wallet_totals.items()},
        })
        profile_after = self._profile()
        self.assertEqual(profile_after["sign"], initial_profile["sign"])
        self.assertEqual(profile_after["icon"], initial_profile["icon"])
        self.assertIn(7020, {row["id"] for row in profile_after["tag_info_list"]})
        for key in set(initial_profile) - {"tag_info_list"}:
            self.assertEqual(profile_after[key], initial_profile[key])
        initial_tags = {canonical(row) for row in initial_profile["tag_info_list"]}
        final_tags = {canonical(row) for row in profile_after["tag_info_list"]}
        self.assertTrue(initial_tags <= final_tags)
        self.assertEqual(self._role_values().get(60201), initial_60201)
        after_claim = self._snapshot()
        duplicate, duplicate_frames, _request = self._call(60054, {
            "point_reward_id_list": list(POINT_IDS),
        })
        self.assertEqual(duplicate["result"], 2)
        self.assertEqual([row.command for row in duplicate_frames], [60055])
        self.assertEqual(self._snapshot(), after_claim)

        stale_session = self.fx.plan._battle_sessions.current()
        before_cold = self._snapshot()
        backend_type = type(self.fx.plan._settings_store.backend)
        original_read_history = backend_type.read_history
        history_reads = []

        def guarded_read_history(store, head, offset, limit):
            history_reads.append((head.stream, offset, limit, head.count))
            if limit != 1 or offset != head.count - 1:
                raise AssertionError(
                    "Osiris cold replay read a materialized history prefix: "
                    f"{head.stream} offset={offset} limit={limit} count={head.count}"
                )
            return original_read_history(store, head, offset, limit)

        original_fingerprint = ReplayCheckpoint._fingerprint

        def guarded_fingerprint(value):
            caller = inspect.currentframe().f_back.f_code.co_name
            if caller == "restore" and isinstance(value, (list, HistoryView)):
                raise AssertionError(
                    "Osiris cold replay fingerprinted a materialized history prefix",
                )
            return original_fingerprint(value)

        with (
            patch.object(backend_type, "read_history", new=guarded_read_history),
            patch.object(HistoryView, "__iter__", side_effect=AssertionError(
                "Osiris cold replay iterated committed HistoryView",
            )),
            patch.object(ReplayCheckpoint, "_fingerprint",
                         staticmethod(guarded_fingerprint)),
        ):
            self._cold()
        self.assertEqual(self._snapshot(), before_cold)
        metrics = self.fx.plan._settings_store.backend.metrics
        self.assertLessEqual(metrics["history_rows_read"], 3, msg=repr(history_reads))
        self.assertLessEqual(len(history_reads), 3)
        self.assertEqual(metrics["records_written"], 0)
        for stream, offset, limit, head_count in history_reads:
            self.assertIn(stream, ("login", "role"))
            self.assertEqual((offset, limit), (head_count - 1, 1))
        self.assertIsNone(self.fx.plan._battle_sessions.current())
        stale_settle, stale_frames, _request = self._settle(stale_session)
        self.assertEqual(stale_settle["result"], 2)
        self.assertEqual([row.command for row in stale_frames], [54033])
        self.assertEqual(self._snapshot(), before_cold)

        cold_commands = [row.command for row in self.fx.init_frames]
        self.assertIn(68171, cold_commands)
        self.assertIn(60201, cold_commands)
        cold_provider = self._notification(
            self.fx.init_frames, 68171, self.fx.plan._codec, "p68_pb.sc_68171",
        )
        self.assertEqual(cold_provider, engine.render(claimed_state))
        cold_points = [
            self.fx.plan._codec.decode("p60_pb.sc_60201", row.body)
            for row in self.fx.init_frames if row.command == 60201
        ]
        osiris_points = [row for row in cold_points
                         if row.get("activity_id") == engine.ACTIVITY_ID]
        self.assertTrue(osiris_points)
        self.assertEqual(osiris_points[-1], engine.point_payload(claimed_state))
        self.assertEqual(self._role_values().get(60201), initial_60201)
        cold_tasks = self._assert_task_owners(
            baseline_limited, baseline_resident, user_level,
        )
        self.assertEqual(cold_tasks, task_rows)
        self.assertEqual(self._role_values()[12009], initial_user)
        self.assertEqual(self._role_values()[32009]["sign"], initial_profile["sign"])
        self.assertEqual(self._role_values()[32009]["icon"], initial_profile["icon"])

    def test_readonly_entry_point_and_stale_ack_rejections(self):
        valid = self._common(5260131)
        later = self._common(5260132)
        sandbox = self._common(5260134)
        wrong_type = deepcopy(valid)
        wrong_type["type"] = 603
        wrong_activity = deepcopy(valid)
        wrong_activity["activity_id"] += 1
        foreign_owner = deepcopy(valid)
        foreign_owner["hero_list"][2]["owner_id"] = self._player_id() + 1
        trial_wrong_role = deepcopy(valid)
        trial_wrong_role["hero_list"] = [
            {"hero_id": 108904, "hero_type": 2, "owner_id": 0},
            {"hero_id": 102003, "hero_type": 2, "owner_id": 0},
            {"hero_id": 108408, "hero_type": 2, "owner_id": 0},
        ]
        duplicate_base = deepcopy(valid)
        duplicate_base["hero_list"] = [
            {"hero_id": 102003, "hero_type": 2, "owner_id": 0},
            {"hero_id": 108904, "hero_type": 2, "owner_id": 0},
            {"hero_id": 108904, "hero_type": 2, "owner_id": 0},
        ]
        values = self._role_values()
        owned = {
            row["hero_base_info"]["id"]
            for row in values[14009]["hero_info_list"]
            if type(row) is dict and type(row.get("hero_base_info")) is dict
        }
        unowned_leader = next((int(base_id) for base_id, hero in data.CONTRACT["heroes"].items()
                               if hero["charactor_type"] == 1
                               and hero["initial_unlock"] == 1
                               and int(base_id) not in owned), None)
        self.assertIsNotNone(unowned_leader, "fixture must retain an unowned initial leader")
        unowned_type1 = deepcopy(valid)
        unowned_type1["hero_list"] = [{
            "hero_id": unowned_leader, "hero_type": 1, "owner_id": 0,
        }]

        cases = (
            ("pre-stage", later),
            ("sandbox locked before all normal clears", sandbox),
            ("foreign battle type; Osiris is type86", wrong_type),
            ("wrong activity", wrong_activity),
            ("foreign owner", foreign_owner),
            ("trial hero in leader slot", trial_wrong_role),
            ("duplicate resolved base hero", duplicate_base),
            ("unowned permanent hero", unowned_type1),
        )
        for label, common in cases:
            with self.subTest(rejection=label):
                self._assert_entry_rejected(common)

        for ids, label in (
            ([POINT_IDS[0], 99999999], "unknown mixed point batch"),
            ([POINT_IDS[0], POINT_IDS[0]], "duplicate point id"),
        ):
            with self.subTest(rejection=label):
                self._assert_rejected_without_mutation(
                    60054, {"point_reward_id_list": ids},
                )

        stale_source = self.fx.game._highest_server_index
        rejected, _frames, _request = self._call(60054, {
            "point_reward_id_list": [POINT_IDS[0]],
        })
        self.assertEqual(rejected["result"], 2)
        before_stale = self._snapshot()
        self.fx.index += 1
        stale = ClientFrame(
            54030, self.fx.index, stale_source - 1,
            self.fx.plan._codec.encode("p54_pb.cs_54030", {
                "common_info": valid, "is_restarted_battle": 0,
            }),
            8,
        )
        with self.assertRaisesRegex(
                InitializationError, "invalid-server-acknowledgement"):
            self.fx.handle(stale)
        self.assertEqual(self._snapshot(), before_stale)
        self.assertIsNone(self.fx.plan._battle_sessions.current())

    def test_foreign_owner_peer_bid_cold_orphan_replacement_and_loss(self):
        initial_wallet = self._wallet()
        session, _frames = self._enter(5260131)
        pending = self._osiris_state()["pending"]
        before_bad_bid = self._snapshot()
        bad_bid, _frames, _request = self._call(54032, {
            "battle_id": session.battle_id + 1,
        })
        self.assertEqual(bad_bid["result"], 2)
        self.assertEqual(self._snapshot(), before_bad_bid)
        self.assertIs(self.fx.plan._battle_sessions.current(), session)

        other_game, _broker = self.fx.auth.authenticate(self.fx.plan, self.fx.session)
        other_init = other_game.handle(ClientFrame(10200, 0, 0, b"", 8))
        other_game.responses_sent(other_init)
        before_foreign_owner = self._snapshot()
        other_request = ClientFrame(
            54032, 1, other_game._highest_server_index,
            self.fx.plan._codec.encode("p54_pb.cs_54032", {
                "battle_id": session.battle_id,
            }),
            8,
        )
        other_frames = other_game.handle(other_request)
        other_game.responses_sent(other_frames)
        other_reply = self.fx.plan._codec.decode(
            "p54_pb.sc_54033",
            next(row for row in other_frames if row.command == 54033).body,
        )
        self.assertEqual(other_reply["result"], 2)
        self.assertEqual(self._snapshot(), before_foreign_owner)
        self.assertIsNone(session.report)

        key, peer = self._ready(session)
        before_foreign_peer = self._snapshot()
        foreign_key = ("osiris-foreign-peer", session.battle_id)
        with self.assertRaises(BattleSessionError):
            self.endpoint._application(
                foreign_key, SimpleNamespace(ready=True),
                AppFrame(1, 132, _mode_report_body(session), rpc_id=2),
            )
        self.assertEqual(self._snapshot(), before_foreign_peer)
        self.assertIsNone(session.report)

        self._cold()
        self.assertEqual(self._osiris_state()["pending"], pending)
        self.assertIsNone(self.fx.plan._battle_sessions.current())
        before_old_lease = self._snapshot()
        old_lease, old_frames, _request = self._settle(session)
        self.assertEqual(old_lease["result"], 2)
        self.assertEqual([row.command for row in old_frames], [54033])
        self.assertEqual(self._snapshot(), before_old_lease)

        old_bid, old_attempt = pending["bid"], pending["attempt"]
        replacement, _frames = self._enter(5260131)
        replacement_pending = self._osiris_state()["pending"]
        self.assertEqual(replacement_pending["attempt"], old_attempt + 1)
        self.assertNotEqual(replacement_pending["bid"], old_bid)
        self.assertEqual(replacement_pending["bid"], replacement.battle_id)
        new_key, new_peer = self._ready(replacement)
        before_stale_peer_report = self._snapshot()
        with self.assertRaises(BattleSessionError):
            self.endpoint._application(
                new_key, new_peer,
                AppFrame(1, 132, _mode_report_body(
                    replacement, battle_id=old_bid,
                ), rpc_id=2),
            )
        self.assertEqual(self._snapshot(), before_stale_peer_report)
        self.assertIsNone(replacement.report)

        _session, loss_frames, loss_result = self._clear_stage(
            5260131, outcome=3, elapsed_ms=120000,
        )
        self.assertEqual(loss_result["result"], 3)
        self.assertEqual(loss_result.get("all_drop_list", []), [])
        self.assertEqual(self._osiris_state()["stages"], {})
        self.assertIsNone(self._osiris_state()["pending"])
        self.assertEqual(self._osiris_state()["recent_report"]["score"], 0)
        self.assertEqual(self._osiris_state()["recent_report"]["best_score"], 0)
        self.assertEqual(engine.point_payload(self._osiris_state())["point"], 0)
        self.assertEqual(self._wallet(), initial_wallet)
        self.assertNotIn(68173, [row.command for row in loss_frames])

    def _fault_patch(self, kind, response_message, outbound_command):
        codec = self.fx.plan._codec
        original_encode = codec.encode
        original_frame = account.encode_server_frame
        if kind == "codec":
            def fail_body(message, payload):
                if message == response_message:
                    raise CodecError(f"injected-osiris-{response_message}-body")
                return original_encode(message, payload)
            return patch.object(codec, "encode", side_effect=fail_body)
        if kind == "frame":
            def fail_frame(frame):
                if frame.command == outbound_command:
                    raise FramingError(f"injected-osiris-{outbound_command}-frame")
                return original_frame(frame)
            return patch.object(account, "encode_server_frame", side_effect=fail_frame)
        if kind == "commit":
            return patch.object(
                self.fx.plan._settings_store.backend,
                "commit",
                side_effect=StoreError(f"injected-osiris-{outbound_command}-sql"),
            )
        raise AssertionError(f"unknown fault kind: {kind}")

    def _assert_fault_atomic(self, command, request, kind, response_message,
                             outbound_command, *, session=None):
        before = self._snapshot()
        response = None
        raised = None
        failure = self._fault_patch(kind, response_message, outbound_command)
        try:
            with failure:
                try:
                    response, _frames, _request = self._call(command, request)
                except (InitializationError, CodecError, FramingError, StoreError) as error:
                    raised = error
            if response is not None:
                self.assertEqual(response["result"], 2)
            else:
                self.assertIsNotNone(raised)
            self.assertEqual(self._snapshot(), before)
            if command == 54030:
                self.assertIsNone(self.fx.plan._battle_sessions.current())
            if command == 54032:
                self.assertIsNotNone(session.report)
                self.assertFalse(session.settled)
                self.assertIsNone(session.response)
        finally:
            self._reconnect()

    def _prime_18_normals(self):
        for stage_id in self._natural_order(NORMAL_STAGE_IDS):
            self._clear_stage(stage_id, outcome=1, elapsed_ms=120000)
        self.assertEqual(engine.point_payload(self._osiris_state())["point"], 18)

    def test_entry_codec_failure_is_atomic_and_retries_once(self):
        request = {"common_info": self._common(5260131), "is_restarted_battle": 0}
        self._assert_fault_atomic(54030, request, "codec", "p54_pb.sc_54003", 54007)
        session, _frames = self._enter(5260131)
        self.assertEqual(self._osiris_state()["revision"], 1)
        self.assertEqual(self._osiris_state()["pending"]["bid"], session.battle_id)

    def test_entry_frame_failure_is_atomic_and_retries_once(self):
        request = {"common_info": self._common(5260131), "is_restarted_battle": 0}
        self._assert_fault_atomic(54030, request, "frame", "p54_pb.sc_54003", 54007)
        session, _frames = self._enter(5260131)
        self.assertEqual(self._osiris_state()["revision"], 1)
        self.assertEqual(self._osiris_state()["pending"]["bid"], session.battle_id)

    def test_entry_sql_failure_is_atomic_and_retries_once(self):
        request = {"common_info": self._common(5260131), "is_restarted_battle": 0}
        self._assert_fault_atomic(54030, request, "commit", "p54_pb.sc_54003", 54007)
        session, _frames = self._enter(5260131)
        self.assertEqual(self._osiris_state()["revision"], 1)
        self.assertEqual(self._osiris_state()["pending"]["bid"], session.battle_id)

    def _prime_settlement_failure(self, kind):
        session, _frames = self._enter(5260131)
        key, peer = self._ready(session)
        self._report(session, key=key, peer=peer, outcome=1, elapsed_ms=120000)
        self._assert_fault_atomic(
            54032, {"battle_id": session.battle_id}, kind,
            "p54_pb.sc_54033", 54033, session=session,
        )
        replacement, _frames = self._enter(5260131)
        replacement_key, replacement_peer = self._ready(replacement)
        self._report(replacement, key=replacement_key, peer=replacement_peer,
                     outcome=1, elapsed_ms=120000)
        response, frames, _request = self._settle(replacement)
        self.assertEqual(response["result"], 0)
        result = self._notification(
            frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        self.assertEqual(result["result"], 1)
        self.assertEqual(set(self._osiris_state()["stages"]), {"5260131"})
        self.assertEqual(self._osiris_state()["revision"], 3)
        self.assertEqual(self._point_receipts(), [])

    def test_settlement_codec_failure_is_atomic_and_retries_once(self):
        self._prime_settlement_failure("codec")

    def test_settlement_frame_failure_is_atomic_and_retries_once(self):
        self._prime_settlement_failure("frame")

    def test_settlement_sql_failure_is_atomic_and_retries_once(self):
        self._prime_settlement_failure("commit")

    def _prime_point_claim_failure(self, kind):
        self._prime_18_normals()
        request = {"point_reward_id_list": list(POINT_IDS)}
        before = self._snapshot()
        before_revision = self._osiris_state()["revision"]
        self._assert_fault_atomic(
            60054, request, kind, "p60_pb.sc_60055", 60055,
        )
        self.assertEqual(self._osiris_state()["revision"], before_revision)
        self.assertEqual(len(self._point_receipts()), 0)
        self.assertEqual(self._wallet(), before["wallet"])
        response, frames, _frame = self._call(60054, request)
        self.assertEqual(response["result"], 0)
        self.assertIn(60107, [row.command for row in frames])
        self.assertEqual(self._osiris_state()["revision"], before_revision + 1)
        self.assertEqual(self._osiris_state()["claimed_points"], list(POINT_IDS))
        self.assertEqual(len(self._point_receipts()), len(POINT_IDS))
        after_success = self._snapshot()
        repeated, _frames, _request = self._call(60054, request)
        self.assertEqual(repeated["result"], 2)
        self.assertEqual(self._snapshot(), after_success)

    def test_point_claim_codec_failure_is_atomic_and_retries_once(self):
        self._prime_point_claim_failure("codec")

    def test_point_claim_frame_failure_is_atomic_and_retries_once(self):
        self._prime_point_claim_failure("frame")

    def test_point_claim_sql_failure_is_atomic_and_retries_once(self):
        self._prime_point_claim_failure("commit")


if __name__ == "__main__":
    import unittest

    unittest.main()
