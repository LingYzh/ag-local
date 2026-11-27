"""Hodur RPC/UDP/SQLite integration through a disposable policy10 account.

The factory and every request use the real Codec, role writer and SQLite CAS.
Battle ModeReports are synthetic UDP inputs; this is not native gameplay or a
native victory check. The formal save and client are never opened.
"""
from collections import Counter
from copy import deepcopy
import inspect
from itertools import count
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h07_account_snapshot as account
from v5_server.business import h07_gear_rpc as gear_rpc
from v5_server.business import h09_confirmed_effects as confirmed_effects
from v5_server.business import h09_hodur as hodur
from v5_server.business import h09_hodur_data as data
from v5_server.business import h09_hodur_tasks as hodur_tasks
from v5_server.business import h09_hodur_projector as mode
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h08_battle_session import BattleSessions
from v5_server.business.h07_gear_rpc import ReplayCheckpoint
from v5_server.business.h09_history import HistoryView
from v5_server.business.h09_hodur_receipts import battle_key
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


ACTIVITY_ID = hodur.ACTIVITY_ID
PROJECTIONS = hodur.get_native_projections()
CHAPTERS = {int(key): row for key, row in PROJECTIONS["chapters"].items()}
STAGES = {int(key): row for key, row in PROJECTIONS["stages"].items()}
EVENTS = {int(key): row for key, row in PROJECTIONS["events"].items()}
OPTIONS = {int(key): row for key, row in PROJECTIONS["options"].items()}
CHALLENGE_STAGES = tuple(CHAPTERS[4]["stages"])
TRIAL_ID = 236
TRIAL_BASE_ID = int(data.TRIAL_DATA["standard"][str(TRIAL_ID)]["hero_id"])


def _varint(value):
    value = int(value)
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


def _mode_report_body(session, *, outcome=1, elapsed_ms=120000, hits=None,
                      characters=None):
    """Build one bounded APC ModeReport with optional signed HP rows."""
    stat_ids = tuple(range(93, 101))
    stat_values = (100,) * len(stat_ids)
    nested = _varint_field(2, elapsed_ms) + _varint_field(3, 0)
    nested += _bytes_field(14, b"".join(_varint(value) for value in stat_ids))
    nested += _bytes_field(15, b"".join(_varint(value) for value in stat_values))
    nested += _varint_field(9, 0) + _varint_field(11, 0)
    if hits is not None:
        nested += _varint_field(4, hits)
    for hero_id, hp, maximum in characters or ():
        # Native int64 uses a two's-complement varint. Exercise signed HP with
        # negative overkill values instead of coercing them to unsigned.
        hp_wire = hp if hp >= 0 else hp + (1 << 64)
        maximum_wire = maximum if maximum >= 0 else maximum + (1 << 64)
        row = (_varint_field(1, hero_id) + _varint_field(2, hp_wire)
               + _varint_field(3, maximum_wire))
        nested += _bytes_field(10, row)
    return (_varint_field(1, session.battle_id)
            + _varint_field(2, session.player_id)
            + _varint_field(3, outcome)
            + _bytes_field(4, nested))


class HodurSqlTests(TestCase):
    def setUp(self):
        self.fx = _borrow_policy10_fixture(self)
        self._battle_ids = count(2**40)
        self._attach_battle_runtime()
        self._initial_hodur_task_ids = set(self._task_rows(
            self.fx.plan._sqlite_runtime.role_state.get("task_projector"),
        ) or {})
        commands = [row.command for row in self.fx.init_frames]
        self.assertEqual(commands.count(89421), 1)
        self.assertIn(10201, commands)
        self.assertEqual(self.fx.game._last_request_index, 0)

    def _attach_battle_runtime(self):
        self.fx.plan._battle_sessions = BattleSessions(
            lambda owner: owner is self.fx.game,
            id_factory=lambda: next(self._battle_ids),
        )
        self.fx.plan._battle_udp_port = 32100
        self.endpoint = BattleEndpoint(self.fx.plan._battle_sessions)

    def _cold(self):
        self.fx.cold()
        self._attach_battle_runtime()
        self.assertEqual(
            [row.command for row in self.fx.init_frames].count(89421), 1,
        )

    def _reconnect(self):
        self.fx.reconnect()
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

    def _common(self, stage_id, *, heroes=(TRIAL_ID,), activity_id=ACTIVITY_ID,
                hero_types=None, battle_type=92, owner_id=0, opts=()):
        types = (2,) * len(heroes) if hero_types is None else tuple(hero_types)
        self.assertEqual(len(types), len(heroes))
        return {
            "type": battle_type,
            "dest": stage_id,
            "activity_id": activity_id,
            "battle_times": 1,
            "index": 0,
            "battle_vs": 305,
            "cooperate_unique_skill_id": 0,
            "cooperate_unique_skill_level": 1,
            "hero_list": [
                {"hero_id": ident, "hero_type": kind, "owner_id": owner_id}
                for ident, kind in zip(heroes, types, strict=True)
            ],
            "mimir_info": [{"mimir_id": 0, "hero_id": 0}],
            "opts": deepcopy(list(opts)),
        }

    def _entry_request(self, stage_id, *, heroes=(TRIAL_ID,), hero_types=None,
                       affixes=(), **kwargs):
        opts = [] if not affixes else [{"key": 1, "value": list(affixes)}]
        return {
            "common_info": self._common(stage_id, heroes=heroes,
                                         hero_types=hero_types, opts=opts, **kwargs),
            "is_restarted_battle": 0,
        }

    def _enter(self, stage_id, *, heroes=(TRIAL_ID,), hero_types=None,
               affixes=(), **kwargs):
        response, frames, request = self._call(
            54030, self._entry_request(stage_id, heroes=heroes,
                                       hero_types=hero_types, affixes=affixes,
                                       **kwargs),
        )
        self.assertEqual(request.command, 54030)
        self.assertEqual(response["result"], 0)
        commands = [row.command for row in frames]
        self.assertTrue({54031, 54003, 54007} <= set(commands))
        session = self.fx.plan._battle_sessions.current()
        self.assertIsNotNone(session)
        self.assertEqual(session.mode, "hodur")
        self.assertEqual(session.stage_id, stage_id)
        self.assertEqual(session.wire_dest, stage_id)
        self.assertEqual(session.hero_ids, tuple(heroes))
        self.assertEqual(session.battle_times, 1)
        self.assertEqual(session.battle_id, int(self._notification(
            frames, 54007, self.fx.plan._codec, "p54_pb.sc_54007",
        )["battle_start"]["battle_id"]))
        self.assertEqual(int(self._notification(
            frames, 54007, self.fx.plan._codec, "p54_pb.sc_54007",
        )["battle_start"]["battle_server_port"]), 32100)
        return session, frames

    def _ready(self, session):
        peer = SimpleNamespace(ready=False)
        body = (_varint_field(1, session.player_id)
                + _varint_field(2, session.battle_id))
        replies = self.endpoint._application(
            ("hodur-synthetic-peer", session.battle_id), peer,
            AppFrame(1, 130, body, rpc_id=1),
        )
        self.assertTrue(any(row.opcode == 125 for row in replies))
        self.assertTrue(peer.ready)
        return ("hodur-synthetic-peer", session.battle_id), peer

    def _report(self, session, *, outcome=1, elapsed_ms=120000, hits=None,
                characters=None, key=None, peer=None):
        if key is None or peer is None:
            key, peer = self._ready(session)
        replies = self.endpoint._application(
            key, peer, AppFrame(1, 132, _mode_report_body(
                session, outcome=outcome, elapsed_ms=elapsed_ms, hits=hits,
                characters=characters,
            ), rpc_id=2),
        )
        self.assertTrue(any(row.opcode == 134 for row in replies))
        self.assertIsNotNone(session.report)
        self.assertEqual(session.report.outcome, outcome)
        return session.report

    def _settle(self, session):
        return self._call(54032, {"battle_id": session.battle_id})

    def _projector(self):
        return self.fx.plan._sqlite_runtime.role_state.get(
            "gear_projectors", {},
        ).get(mode.REPLAY_KEY)

    def _state(self):
        projector = self._projector()
        return None if projector is None else projector.private_state_dto()

    @staticmethod
    def _task_rows(owner):
        if owner is None:
            return None
        return {
            ident: deepcopy(owner.tasks[ident])
            for ident in hodur_tasks.TASK_IDS if ident in owner.tasks
        }

    def _battle_receipts(self):
        return self.fx.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,family,input_sha256,result_payload "
            "FROM claim_receipts WHERE family IN "
            "('hodur_battle_begin','hodur_battle_result') ORDER BY receipt_key",
        ).fetchall()

    def _snapshot(self):
        runtime = self.fx.plan._sqlite_runtime
        settings = self.fx.plan._settings_store.snapshot()
        role_owner = runtime.role_state.get("task_projector")
        published_owner = runtime.task_state.get("projector")
        return {
            "summary": self.fx.auth.summary(self.fx.plan),
            "settings_revision": settings["revision"],
            "role_transaction_count": len(settings["role_transactions"]),
            "commit_id": runtime.store.commit_id,
            "frontier": {name: head.count for name, head in runtime.store.heads.items()},
            "state": deepcopy(self._state()),
            "wallet": deepcopy(self.fx._wallet_balances()),
            "role_tasks": self._task_rows(role_owner),
            "published_tasks": self._task_rows(published_owner),
            "battle_receipts": self._battle_receipts(),
        }

    def _assert_entry_rejected(self, request, *, expected_current=None):
        before = self._snapshot()
        response, frames, _ = self._call(54030, request)
        self.assertEqual(response["result"], 2)
        self.assertEqual([row.command for row in frames], [54031])
        self.assertEqual(self._snapshot(), before)
        current = self.fx.plan._battle_sessions.current()
        if expected_current is not None:
            self.assertIs(current, expected_current)
        else:
            self.assertTrue(current is None or current.settled)

    def _assert_rpc_rejected(self, command, request):
        before = self._snapshot()
        response, frames, _ = self._call(command, request)
        self.assertEqual(response["result"], 2)
        if command == 89426:
            self.assertEqual(response["round"], 0)
        self.assertEqual([row.command for row in frames], [command + 1])
        self.assertEqual(self._snapshot(), before)

    def _fault_patch(self, kind):
        codec = self.fx.plan._codec
        original_encode = codec.encode
        original_frame = account.encode_server_frame
        if kind == "body":
            def fail_body(message, payload):
                if message == "p54_pb.sc_54003":
                    raise CodecError("injected-hodur-player-body")
                return original_encode(message, payload)
            return patch.object(codec, "encode", side_effect=fail_body)
        if kind == "frame":
            def fail_frame(frame):
                if frame.command == 54007:
                    raise FramingError("injected-hodur-battle-start-frame")
                return original_frame(frame)
            return patch.object(account, "encode_server_frame", side_effect=fail_frame)
        if kind == "settle-body":
            def fail_body(message, payload):
                if (message == "p54_pb.sc_54033" and type(payload) is dict
                        and "battle_result" in payload):
                    raise CodecError("injected-hodur-settlement-body")
                return original_encode(message, payload)
            return patch.object(codec, "encode", side_effect=fail_body)
        if kind == "settle-frame":
            def fail_frame(frame):
                if frame.command == 54033:
                    payload = codec.decode("p54_pb.sc_54033", frame.body)
                    if "battle_result" in payload:
                        raise FramingError("injected-hodur-settlement-frame")
                return original_frame(frame)
            return patch.object(account, "encode_server_frame", side_effect=fail_frame)
        if kind == "commit":
            return patch.object(
                self.fx.plan._settings_store.backend,
                "commit",
                side_effect=StoreError("injected-hodur-sql-commit"),
            )
        raise AssertionError(f"unknown fault kind: {kind}")

    def _assert_entry_fault(self, kind, stage_id):
        before = self._snapshot()
        error = None
        response = None
        try:
            with self._fault_patch(kind):
                try:
                    response, _frames, _request = self._call(
                        54030, self._entry_request(stage_id),
                    )
                except (InitializationError, CodecError, FramingError, StoreError) as exc:
                    error = exc
            if response is not None:
                self.assertEqual(response["result"], 2)
            else:
                self.assertIsNotNone(error)
            self.assertEqual(self._snapshot(), before)
            self.assertIsNone(self.fx.plan._battle_sessions.current())
        finally:
            self._reconnect()

    def _assert_settle_commit_fault(self, session):
        before = self._snapshot()
        error = None
        response = None
        try:
            with self._fault_patch("commit"):
                try:
                    response, _frames, _request = self._settle(session)
                except (InitializationError, StoreError) as exc:
                    error = exc
            if response is not None:
                self.assertEqual(response["result"], 2)
            else:
                self.assertIsNotNone(error)
            self.assertEqual(self._snapshot(), before)
            self.assertIsNotNone(session.report)
            self.assertFalse(session.settled)
            self.assertIsNone(session.response)
        except Exception:
            raise

    def _lease_snapshot(self):
        session = self.fx.plan._battle_sessions.current()
        if session is None:
            return None
        return {
            "identity": id(session),
            "battle_id": session.battle_id,
            "player_id": session.player_id,
            "mode": session.mode,
            "stage_id": session.stage_id,
            "wire_dest": session.wire_dest,
            "hero_ids": tuple(session.hero_ids),
            "report": session.report,
            "response": session.response,
            "settled": session.settled,
        }

    def _assert_settle_transport_fault(self, kind, session):
        before = self._snapshot()
        before_lease = self._lease_snapshot()
        error = None
        response = None
        with self._fault_patch(kind) as injected:
            try:
                response, _frames, _request = self._settle(session)
            except (InitializationError, CodecError, FramingError, StoreError) as exc:
                error = exc
        if kind == "settle-body":
            self.assertTrue(any(
                call.args and call.args[0] == "p54_pb.sc_54033"
                for call in injected.call_args_list
            ))
        else:
            self.assertTrue(any(
                call.args and call.args[0].command == 54033
                for call in injected.call_args_list
            ))
        if response is not None:
            self.assertEqual(response["result"], 2)
        else:
            self.assertIsNotNone(error)
        self.assertEqual(self._snapshot(), before)
        self.assertEqual(self._lease_snapshot(), before_lease)
        self.assertIs(self.fx.plan._battle_sessions.current(), session)
        self.assertIsNotNone(session.report)
        self.assertFalse(session.settled)
        self.assertIsNone(session.response)
        key = canonical(battle_key(
            self._state()["save_id"], "result", session.battle_id,
        )).decode("ascii")
        self.assertIsNone(self.fx.plan._sqlite_runtime.store.receipt(key))
        retry_error = None
        try:
            retry_response, _retry_frames, _ = self._settle(session)
        except InitializationError as exc:
            retry_error = exc
        else:
            self.fail(f"same-connection retry was not closed: {retry_response!r}")
        self.assertEqual(retry_error.code, "connection-closed")
        self.assertEqual(self._snapshot(), before)
        self.assertEqual(self._lease_snapshot(), before_lease)

    def _task_owner_pair(self):
        runtime = self.fx.plan._sqlite_runtime
        role = runtime.role_state.get("task_projector")
        published = runtime.task_state.get("projector")
        return self._task_rows(role), self._task_rows(published), role, published

    def _install_synthetic_captured_tasks(self, plan):
        """Load a captured-style Task owner into this isolated SQL fixture."""
        from v5_server.business import h07_task_rewards as task_rewards

        values = gear_rpc._seed_values(plan)
        projector = task_rewards.TaskProjector(values)
        runtime = plan._sqlite_runtime
        runtime.role_state["task_projector"] = projector
        runtime.task_state["projector"] = deepcopy(projector)
        runtime.role_checkpoint.clear()
        runtime.task_checkpoint.clear()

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
            provider_commands={89421, 11001, 12009, 13009, 14009, 15009,
                              17007, 17009, 32009, 46011, 60201},
            private_projectors=private,
        )
        values.update(overlays)
        values[14009] = own
        return values

    @staticmethod
    def _owned_hero_ids(own):
        return {
            row["hero_base_info"]["id"]
            for row in own.get("hero_info_list", [])
            if type(row) is dict and type(row.get("hero_base_info")) is dict
        }

    def _asset_snapshot(self):
        values = self._role_values()
        return {
            "own": deepcopy(values[14009]),
            "equipment": deepcopy(values.get(13009)),
            "servants": deepcopy(values.get(46011)),
            "wallet": deepcopy(self.fx._wallet_balances()),
        }

    def _assert_battle_receipt(self, save_id, phase, session):
        key = canonical(battle_key(save_id, phase, session.battle_id)).decode("ascii")
        receipt = self.fx.plan._sqlite_runtime.store.receipt(key)
        self.assertIsNotNone(receipt)
        self.assertEqual(receipt["family"], "hodur_battle_" + phase)
        self.assertEqual(receipt["result"], {"items": []})
        return key

    def _task_reward_receipts(self):
        return self.fx.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,family,input_sha256,result_payload FROM claim_receipts "
            "WHERE family='task_reward_permanent' ORDER BY receipt_key",
        ).fetchall()

    def _normal_stages(self):
        return [stage for chapter in (1, 2, 3) for stage in CHAPTERS[chapter]["stages"]]

    def _select_event_for_stage(self, stage_id, *, choice_index=0):
        event_id = STAGES[stage_id]["event_lock"]
        if not event_id:
            return None
        event = EVENTS[event_id]
        chapter_id = STAGES[stage_id]["chapter_id"]
        condition = event["condition"]
        if condition:
            self.assertEqual(self._state()["normal"][str(chapter_id)]["clears"].get(str(condition)), 1)
        option_id = event["options"][choice_index % len(event["options"])]
        response, frames, _ = self._call(89426, {
            "activity_id": ACTIVITY_ID,
            "chapter_id": chapter_id,
            "option_id": option_id,
        })
        self.assertEqual(response["result"], 0)
        self.assertEqual(response["round"], len(self._state()["normal"][str(chapter_id)]["options"]))
        self.assertIn(89427, [row.command for row in frames])
        self.assertIn(option_id, self._state()["normal"][str(chapter_id)]["options"])
        self.assertIn(OPTIONS[option_id]["buff_id"], hodur.normal_entry_plan(
            self._state(), ACTIVITY_ID, stage_id,
        )["buff_ids"])
        return event_id

    def _resolve_normal(self, stage_id, *, entry_faults=False, result_commit_fault=False):
        if entry_faults:
            self._assert_entry_fault("body", stage_id)
            self._assert_entry_fault("frame", stage_id)
        session, frames = self._enter(stage_id)
        self.assertNotIn(TRIAL_BASE_ID, self._owned_hero_ids(self._role_values()[14009]))
        pending = self._state()["pending"]
        self.assertEqual(pending["battle_id"], session.battle_id)
        self.assertEqual(pending["stage_id"], stage_id)
        save_id = self._state()["save_id"]
        begin_key = self._assert_battle_receipt(save_id, "begin", session)

        if entry_faults:
            old_token, old_bid = pending["token"], pending["battle_id"]
            self._cold()
            self.assertEqual(self._state()["pending"], pending)
            self.assertEqual(
                self.fx.plan._sqlite_runtime.store.receipt(begin_key)["family"],
                "hodur_battle_begin",
            )
            self.fx.plan._battle_sessions = BattleSessions(
                lambda owner: owner is self.fx.game, id_factory=lambda: old_bid,
            )
            self.endpoint = BattleEndpoint(self.fx.plan._battle_sessions)
            self._assert_entry_rejected(self._entry_request(stage_id))
            self.fx.plan._battle_sessions = BattleSessions(
                lambda owner: owner is self.fx.game,
                id_factory=lambda: next(self._battle_ids),
            )
            self.endpoint = BattleEndpoint(self.fx.plan._battle_sessions)
            session, frames = self._enter(stage_id)
            pending = self._state()["pending"]
            self.assertNotEqual(pending["token"], old_token)
            self.assertNotEqual(pending["battle_id"], old_bid)
            self.assertNotIn(old_bid, (pending["battle_id"],))
            begin_key = self._assert_battle_receipt(save_id, "begin", session)

        self._report(session, outcome=1, elapsed_ms=120000)
        if result_commit_fault:
            self._assert_settle_commit_fault(session)
            failed_pending = deepcopy(self._state()["pending"])
            self._reconnect()
            self.assertEqual(self._state()["pending"], failed_pending)
            failed_bid = failed_pending["battle_id"]
            failed_token = failed_pending["token"]
            session, frames = self._enter(stage_id)
            replacement = self._state()["pending"]
            self.assertNotEqual(replacement["battle_id"], failed_bid)
            self.assertNotEqual(replacement["token"], failed_token)
            self._assert_battle_receipt(self._state()["save_id"], "begin", session)
            self._report(session, outcome=1, elapsed_ms=120000)
        response, settle_frames, _request = self._settle(session)
        self.assertEqual(response["result"], 0)
        result = self._notification(
            settle_frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        self.assertEqual(result["result"], 1)
        self.assertEqual(result["dest"], stage_id)
        self.assertEqual(result.get("hero_id_list", []), [TRIAL_ID])
        self.assertEqual(result.get("all_drop_list", []), [])
        self.assertIn(89421, [row.command for row in frames + settle_frames])
        self._assert_battle_receipt(save_id, "result", session)
        before_duplicate = self._snapshot()
        duplicate, _duplicate_frames, _ = self._settle(session)
        self.assertEqual(duplicate["result"], 0)
        self.assertEqual(self._snapshot(), before_duplicate)
        self.assertEqual(self._state()["normal"][str(STAGES[stage_id]["chapter_id"])]["clears"][str(stage_id)], 1)
        self.assertNotIn(TRIAL_BASE_ID, self._owned_hero_ids(self._role_values()[14009]))

    def _challenge_report_and_settle(self, session, *, outcome=1,
                                     elapsed_ms=300000, hits=None,
                                     hp=900000, hero_id=TRIAL_BASE_ID):
        self._report(session, outcome=outcome, elapsed_ms=elapsed_ms,
                     hits=hits, characters=[(hero_id, hp, 1000000)])
        return self._settle_report(session, outcome)

    def _settle_report(self, session, outcome):
        response, frames, _ = self._settle(session)
        self.assertEqual(response["result"], 0)
        result = self._notification(
            frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        self.assertEqual(result["result"], outcome)
        self.assertEqual(result.get("all_drop_list", []), [])
        self.assertEqual(result.get("hero_id_list", []), list(session.hero_ids))
        return frames

    def _replace_pending_challenge(self, stage_id, affixes, *,
                                   heroes=(TRIAL_ID,), hero_types=None):
        old = deepcopy(self._state()["pending"])
        self._cold()
        self.assertEqual(self._state()["pending"], old)
        session, _frames = self._enter(stage_id, heroes=heroes,
                                       hero_types=hero_types,
                                       affixes=affixes)
        pending = self._state()["pending"]
        self.assertNotEqual(pending["token"], old["token"])
        self.assertNotEqual(pending["battle_id"], old["battle_id"])
        return session

    def test_natural_full_sql_normal_challenge_retry_and_receipts(self):
        self.assertIsNone(self._state())
        initial = self._snapshot()
        initial_assets = self._asset_snapshot()
        initial_owned = self._owned_hero_ids(initial_assets["own"])
        self.assertIn(1084, initial_owned, "fresh fixture naturally owns hero 1084")
        normal_first = self._normal_stages()[0]
        self._assert_entry_rejected(self._entry_request(normal_first + 999))
        self._assert_entry_rejected(self._entry_request(
            CHALLENGE_STAGES[0], affixes=(80478,),
        ))
        self._assert_entry_rejected(self._entry_request(
            normal_first, heroes=(236, 236),
        ))
        self._assert_entry_rejected(self._entry_request(
            normal_first, owner_id=self._player_id() + 1,
        ))
        self._assert_entry_rejected(self._entry_request(
            normal_first, heroes=(TRIAL_ID,), battle_type=91,
        ))
        self._assert_entry_rejected(self._entry_request(
            normal_first, heroes=(999999,),
        ))
        self._assert_rpc_rejected(89426, {
            "activity_id": ACTIVITY_ID, "chapter_id": 1, "option_id": 999999,
        })
        self.assertEqual(self._snapshot(), initial)

        stages = self._normal_stages()
        self.assertEqual(len(stages), 8)
        self._resolve_normal(stages[0], entry_faults=True, result_commit_fault=True)
        selected_events = set()
        for index, stage_id in enumerate(stages[1:], start=1):
            event_id = self._select_event_for_stage(stage_id, choice_index=index)
            if event_id is not None:
                self.assertNotIn(event_id, selected_events)
                selected_events.add(event_id)
                if event_id == 101:
                    self._assert_rpc_rejected(89426, {
                        "activity_id": ACTIVITY_ID, "chapter_id": 1,
                        "option_id": EVENTS[event_id]["options"][index % 2],
                    })
            self._resolve_normal(stage_id)
        self.assertEqual(selected_events, set(EVENTS))

        state = self._state()
        self.assertEqual(sum(len(row["clears"]) for row in state["normal"].values()), 8)
        task_ids = set(hodur_tasks.TASK_IDS)
        role_rows, published_rows, role_owner, published_owner = self._task_owner_pair()
        self.assertEqual(role_rows, published_rows)
        self.assertIsNotNone(role_owner)
        self.assertIsNotNone(published_owner)
        self.assertEqual(role_owner.user_level, published_owner.user_level)
        user_level = self._role_values()[12009]["user_level"]
        if 30 <= user_level <= 100:
            self.assertEqual(set(role_rows), task_ids)
            self.assertEqual({key: row["progress"] for key, row in role_rows.items()},
                             {ident: 1 for ident in task_ids})
        else:
            self.assertLess(user_level, 30)
            self.assertFalse(task_ids & set(role_rows))
            self.assertFalse(task_ids & set(published_rows))
            self.assertEqual(self._initial_hodur_task_ids, set())
            self.assertEqual(set(role_rows), self._initial_hodur_task_ids)
        self.assertFalse(task_ids & data.FROZEN_LIMITED_TASK_IDS)
        self.assertEqual(
            self.fx.plan._sqlite_runtime.role_state["task_projector"].tasks,
            self.fx.plan._sqlite_runtime.task_state["projector"].tasks,
        )

        before_reset = deepcopy(state)
        reset, reset_frames, _ = self._call(89422, {
            "activity_id": ACTIVITY_ID, "chapter_id": 1,
        })
        self.assertEqual(reset, {"result": 0})
        self.assertNotIn(89421, [row.command for row in reset_frames])
        after_reset = self._state()
        first_chapter = after_reset["normal"]["1"]
        self.assertEqual(first_chapter["clears"], {
            str(stage): 0 for stage in CHAPTERS[1]["stages"]
        })
        self.assertEqual(first_chapter["options"], [])
        self.assertEqual(first_chapter["events_ever"], before_reset["normal"]["1"]["events_ever"])
        self._assert_entry_rejected(self._entry_request(CHAPTERS[1]["stages"][1]))
        self.assertEqual(
            hodur.normal_entry_plan(after_reset, ACTIVITY_ID, CHAPTERS[2]["stages"][0])["stage_id"],
            CHAPTERS[2]["stages"][0],
        )
        if role_rows:
            self.assertEqual(self._task_owner_pair()[0], role_rows)

        # Early settlement retains a partial best, suppresses an 89421 rewrite,
        # and allows a new generation with a different affix.
        early_affixes = (80478,)
        early, early_entry_frames = self._enter(
            CHALLENGE_STAGES[0], heroes=(1084,), hero_types=(1,),
            affixes=early_affixes,
        )
        early_player = self._notification(
            early_entry_frames, 54003, self.fx.plan._codec, "p54_pb.sc_54003",
        )["player_info"]["player_battle_info"]["hero_list"][0]
        self.assertEqual(early_player["hero_base_info"]["id"], 1084)
        self.assertIn("weapon", early_player["hero_base_info"])
        owned_row = next(
            row for row in initial_assets["own"]["hero_info_list"]
            if row["hero_base_info"]["id"] == 1084
        )
        expected_equip_ids = [
            slot["equip_id"] for slot in sorted(owned_row.get("equip", []),
                                                  key=lambda row: row["pos"])
            if slot["equip_id"]
        ]
        self.assertEqual(
            [row["equip_id"] for row in early_player.get("equip_list", [])],
            expected_equip_ids,
        )
        self.assertIsInstance(initial_assets["equipment"].get("equip_list"), list)
        servant_uid = owned_row["hero_base_info"]["weapon"].get("servant_uid", 0)
        if servant_uid:
            servant_rows = {
                row["uid"]: row for row in initial_assets["servants"]["servant_list"]
            }
            servant = servant_rows[servant_uid]
            self.assertEqual(early_player["hero_base_info"]["servant"], {
                "id": servant["id"], "stage": servant["stage"],
            })
        else:
            self.assertNotIn("servant", early_player["hero_base_info"])
        owned_aliases = early.selection_snapshot["aliases"][1084]
        self.assertTrue(owned_aliases)
        report_alias = next((ident for ident in owned_aliases if ident != 1084), 1084)
        self.assertIn(report_alias, owned_aliases)
        self.assertEqual(self._owned_hero_ids(self._role_values()[14009]), initial_owned)
        early_begin = self._state()["pending"]
        early_key = self._assert_battle_receipt(self._state()["save_id"], "begin", early)
        self.assertEqual(early.mode, "hodur")
        self.assertEqual(early_begin["affixes"], list(early_affixes))
        missing_key, missing_peer = self._ready(early)
        self._report(early, outcome=1, elapsed_ms=300000, hits=None,
                     characters=None, key=missing_key, peer=missing_peer)
        before_missing_hp = self._snapshot()
        missing_hp, missing_frames, _ = self._settle(early)
        self.assertEqual(missing_hp["result"], 2)
        self.assertEqual(self._snapshot(), before_missing_hp)
        self.assertEqual([row.command for row in missing_frames], [54033])

        mismatch = self._replace_pending_challenge(
            CHALLENGE_STAGES[0], early_affixes,
            heroes=(1084,), hero_types=(1,),
        )
        self._report(mismatch, outcome=1, elapsed_ms=300000, hits=None,
                     characters=[(999999, 900000, 1000000)])
        before_alias = self._snapshot()
        alias_rejected, alias_frames, _ = self._settle(mismatch)
        self.assertEqual(alias_rejected["result"], 2)
        self.assertEqual([row.command for row in alias_frames], [54033])
        self.assertEqual(self._snapshot(), before_alias)

        body_failed = self._replace_pending_challenge(
            CHALLENGE_STAGES[0], early_affixes,
            heroes=(1084,), hero_types=(1,),
        )
        self._report(body_failed, elapsed_ms=300000, hits=None,
                     characters=[(report_alias, 750000, 1000000)])
        self.assertIsNone(body_failed.report.total_hitted_num)
        self._assert_settle_transport_fault("settle-body", body_failed)
        body_failed_pending = deepcopy(self._state()["pending"])
        body_failed_snapshot = self._snapshot()
        self._assert_battle_receipt(self._state()["save_id"], "begin", body_failed)
        self._cold()
        self.assertEqual(self._state()["pending"], body_failed_pending)
        self.assertEqual(self._snapshot(), body_failed_snapshot)

        frame_failed, _frame_entry = self._enter(
            CHALLENGE_STAGES[0], heroes=(1084,), hero_types=(1,),
            affixes=early_affixes,
        )
        self.assertNotEqual(self._state()["pending"]["battle_id"],
                            body_failed_pending["battle_id"])
        self._report(frame_failed, elapsed_ms=300000, hits=None,
                     characters=[(report_alias, 750000, 1000000)])
        self._assert_settle_transport_fault("settle-frame", frame_failed)
        frame_failed_pending = deepcopy(self._state()["pending"])
        frame_failed_snapshot = self._snapshot()
        self._assert_battle_receipt(self._state()["save_id"], "begin", frame_failed)
        self._cold()
        self.assertEqual(self._state()["pending"], frame_failed_pending)
        self.assertEqual(self._snapshot(), frame_failed_snapshot)

        early, _early_entry = self._enter(
            CHALLENGE_STAGES[0], heroes=(1084,), hero_types=(1,),
            affixes=early_affixes,
        )
        self.assertNotEqual(self._state()["pending"]["battle_id"],
                            frame_failed_pending["battle_id"])
        self._report(early, elapsed_ms=300000, hits=None,
                     characters=[(report_alias, 750000, 1000000)])
        early_frames = self._settle_report(early, 1)
        self._assert_battle_receipt(self._state()["save_id"], "begin", early)
        self._assert_battle_receipt(self._state()["save_id"], "result", early)
        self.assertIn(89421, [row.command for row in early_frames])
        self.assertEqual(early.report.characters[0][1], 750000)
        self.assertEqual(self._state()["challenge"]["heroes"][0]["hero_id"], 1084)
        self.assertEqual(self._state()["challenge"]["heroes"][0]["hero_blood"], 750000)
        self.assertEqual(self._asset_snapshot(), initial_assets)
        self.assertEqual(self._owned_hero_ids(self._role_values()[14009]), initial_owned)
        partial = self._state()["challenge"]["scores"][str(CHALLENGE_STAGES[0])]
        self.assertEqual(partial, 220000)  # Unknown hits contribute no hit bonus.
        challenge_state = self._state()["challenge"]
        partial_best_before = challenge_state["best_score"]
        generation_before = challenge_state["generation"]
        early_settled, early_settle_frames, _ = self._call(89424, {
            "activity_id": ACTIVITY_ID,
        })
        self.assertEqual(early_settled, {"result": 0})
        self.assertNotIn(89421, [row.command for row in early_settle_frames])
        challenge_state = self._state()["challenge"]
        self.assertFalse(challenge_state["active"])
        self.assertEqual(challenge_state["scores"], {})
        self.assertEqual(challenge_state["best_score"], max(partial_best_before, partial))

        # Full four boss run, including a loss/retry whose retry entry uses the
        # previous valid HP, locked affixes, known hit score, and a signed HP row.
        full_affixes = (80479,)
        first, first_frames = self._enter(CHALLENGE_STAGES[0], affixes=full_affixes)
        full_begin = self._state()["pending"]
        self.assertGreater(full_begin["generation"], generation_before)
        self.assertEqual(full_begin["affixes"], list(full_affixes))
        self._assert_battle_receipt(self._state()["save_id"], "begin", first)
        changed_affix = self._entry_request(
            CHALLENGE_STAGES[1], affixes=(80478,),
        )
        self._assert_entry_rejected(changed_affix, expected_current=first)
        first_result_frames = self._challenge_report_and_settle(
            first, elapsed_ms=300000, hits=0, hp=900000,
        )
        first_score = self._state()["challenge"]["scores"][str(CHALLENGE_STAGES[0])]
        self.assertEqual(first_score, 275000)  # Known zero hits earns its bonus.
        self.assertTrue({89421, 54033} <= set(
            [row.command for row in first_frames + first_result_frames]
        ))

        failed, _failed_frames = self._enter(CHALLENGE_STAGES[1], affixes=full_affixes)
        before_failure_hp = self._state()["pending"]["before"]
        self.assertEqual(before_failure_hp[0]["hero_blood"], 900000)
        failed_frames = self._challenge_report_and_settle(
            failed, outcome=3, elapsed_ms=300000, hits=None, hp=0,
        )
        self.assertNotIn(str(CHALLENGE_STAGES[1]), self._state()["challenge"]["scores"])
        self.assertEqual(self._state()["challenge"]["heroes"][0]["hero_blood"], 0)
        self.assertIn(89421, [row.command for row in failed_frames])

        retry, _retry_frames = self._enter(CHALLENGE_STAGES[1], affixes=full_affixes)
        retry_pending = self._state()["pending"]
        self.assertTrue(retry_pending["retry"])
        self.assertEqual(retry_pending["before"][0]["hero_blood"], 900000)
        self._challenge_report_and_settle(
            retry, elapsed_ms=300000, hits=0, hp=800000,
        )
        self.assertIn(str(CHALLENGE_STAGES[1]), self._state()["challenge"]["scores"])

        third, _third_frames = self._enter(CHALLENGE_STAGES[2], affixes=full_affixes)
        self.assertEqual(self._state()["pending"]["before"][0]["hero_blood"], 800000)
        self._challenge_report_and_settle(
            third, elapsed_ms=300000, hits=1, hp=700000,
        )
        fourth, _fourth_frames = self._enter(CHALLENGE_STAGES[3], affixes=full_affixes)
        self.assertEqual(self._state()["pending"]["before"][0]["hero_blood"], 700000)
        self._challenge_report_and_settle(
            fourth, elapsed_ms=300001, hits=None, hp=-5,
        )
        self.assertEqual(fourth.report.characters[0][1], -5)
        self.assertEqual(self._state()["challenge"]["heroes"][0]["hero_blood"], 0)
        self.assertEqual(
            set(self._state()["challenge"]["scores"]),
            {str(stage) for stage in CHALLENGE_STAGES},
        )
        full_total = sum(self._state()["challenge"]["scores"].values())
        self.assertGreater(full_total, 0)
        for session in (first, failed, retry, third, fourth):
            save_id = self._state()["save_id"]
            self._assert_battle_receipt(save_id, "begin", session)
            self._assert_battle_receipt(save_id, "result", session)

        settle_response, settle_frames, _ = self._call(89424, {
            "activity_id": ACTIVITY_ID,
        })
        self.assertEqual(settle_response, {"result": 0})
        self.assertNotIn(89421, [row.command for row in settle_frames])
        settled = self._state()["challenge"]
        self.assertFalse(settled["active"])
        self.assertEqual(settled["scores"], {})
        self.assertEqual(settled["best_score"], max(partial, full_total))
        self.assertEqual(settled["best_affixes"], 1)
        receipt_rows = self._battle_receipts()
        receipt_counts = Counter(row[1] for row in receipt_rows)
        self.assertEqual(receipt_counts["hodur_battle_begin"], 20)
        self.assertEqual(receipt_counts["hodur_battle_result"], 14)
        self.assertEqual(len({row[0] for row in receipt_rows}), len(receipt_rows))
        for receipt_key, _family, _input_sha, _payload in receipt_rows:
            self.assertEqual(
                self.fx.plan._sqlite_runtime.store.receipt(receipt_key)["result"],
                {"items": []},
            )
        self.assertNotIn(TRIAL_BASE_ID, self._owned_hero_ids(self._role_values()[14009]))

        stale_session = self.fx.plan._battle_sessions.current()
        self.assertIsNotNone(stale_session)
        before_cold = self._snapshot()
        backend_type = type(self.fx.plan._settings_store.backend)
        original_read_history = backend_type.read_history
        history_reads = []

        def guarded_read_history(store, head, offset, limit):
            history_reads.append((head.stream, offset, limit, head.count))
            if limit != 1 or offset != head.count - 1:
                raise AssertionError(
                    "Hodur cold replay read a materialized history prefix: "
                    f"{head.stream} offset={offset} limit={limit} count={head.count}"
                )
            return original_read_history(store, head, offset, limit)

        original_fingerprint = ReplayCheckpoint._fingerprint

        def guarded_fingerprint(value):
            caller = inspect.currentframe().f_back.f_code.co_name
            if caller == "restore" and isinstance(value, (list, HistoryView)):
                raise AssertionError(
                    "Hodur cold replay fingerprinted a materialized history prefix",
                )
            return original_fingerprint(value)

        with (
            patch.object(backend_type, "read_history", new=guarded_read_history),
            patch.object(HistoryView, "__iter__", side_effect=AssertionError(
                "Hodur cold replay iterated committed HistoryView",
            )),
            patch.object(ReplayCheckpoint, "_fingerprint",
                         staticmethod(guarded_fingerprint)),
        ):
            self._cold()
        self.assertEqual(self._snapshot(), before_cold)
        self.assertEqual(self._state()["challenge"], settled)
        self.assertEqual(self.fx.plan._settings_store.backend._conn.execute(
            "SELECT COUNT(*) FROM claim_receipts WHERE family='hodur_battle_begin'",
        ).fetchone()[0], receipt_counts["hodur_battle_begin"])
        self.assertEqual(self.fx.plan._settings_store.backend._conn.execute(
            "SELECT COUNT(*) FROM claim_receipts WHERE family='hodur_battle_result'",
        ).fetchone()[0], receipt_counts["hodur_battle_result"])
        self.assertEqual(receipt_counts["hodur_battle_begin"], receipt_counts["hodur_battle_result"] + 6)
        cold_metrics = self.fx.plan._settings_store.backend.metrics
        self.assertLessEqual(cold_metrics["history_rows_read"], 3,
                             msg=repr(history_reads))
        self.assertLessEqual(len(history_reads), 3)
        self.assertEqual(cold_metrics["records_written"], 0)
        for stream, offset, limit, head_count in history_reads:
            self.assertIn(stream, ("login", "role"))
            self.assertEqual((offset, limit), (head_count - 1, 1))
        self.assertIsNone(self.fx.plan._battle_sessions.current())
        stale_result, stale_frames, _ = self._settle(stale_session)
        self.assertEqual(stale_result["result"], 2)
        self.assertEqual([row.command for row in stale_frames], [54033])
        self.assertEqual(self._snapshot(), before_cold)

        # This is an explicit offline full audit, separate from startup cold
        # reconstruction above. It is allowed to scan every SQL history row.
        backend = self.fx.plan._settings_store.backend
        audit = confirmed_effects.verify_reconstruction(backend)
        self.assertGreaterEqual(audit["commits"], 1)
        self.assertTrue(backend.full_verify())
        self.assertEqual(self._snapshot(), before_cold)

    def test_synthetic_captured_tasks_use_original_sql_claim_and_dedupe(self):
        """Synthetic Task rows exercise the original owner, never natural eligibility."""
        from v5_server.business import h07_task_rewards as task_rewards

        user_level = self._role_values()[12009]["user_level"]
        self.assertLess(user_level, 30)
        original_initial_task_state = task_rewards.initial_task_state

        def synthetic_captured_rows(values):
            rows = original_initial_task_state(values)
            for ident in sorted(hodur_tasks.TASK_IDS):
                rows[ident] = {
                    "id": ident, "progress": 1, "complete_flag": 0,
                    "expired_timestamp": 0,
                }
            return rows

        # Build this separate low-level plan with captured-style rows. Only
        # normal Task RPCs below may write its SQLite state or rewards.
        synthetic_patch = patch.object(
            task_rewards, "initial_task_state", new=synthetic_captured_rows,
        )
        synthetic_patch.start()
        self.addCleanup(synthetic_patch.stop)
        self._cold()
        self._install_synthetic_captured_tasks(self.fx.plan)

        task_ids = set(hodur_tasks.TASK_IDS)
        role_rows, published_rows, role_owner, published_owner = self._task_owner_pair()
        self.assertIsNotNone(role_owner)
        self.assertIsNotNone(published_owner)
        self.assertEqual(role_rows, published_rows)
        self.assertEqual(set(role_rows), task_ids)
        self.assertEqual({ident: row["progress"] for ident, row in role_rows.items()},
                         {ident: 1 for ident in task_ids})
        self.assertTrue(all(row["complete_flag"] == 0 for row in role_rows.values()))

        before_claim = self._snapshot()
        response, _frames, _request = self._call(28014, {
            "type": 211, "id_list": sorted(task_ids),
        })
        self.assertEqual(response["result"], 0)
        expected_rewards = [
            {"id": item_id, "num": amount}
            for ident in sorted(task_ids)
            for item_id, amount in hodur_tasks.TASKS[ident]["reward"]
        ]
        self.assertEqual(response["reward_list"], expected_rewards)
        role_rows, published_rows, _role_owner, _published_owner = self._task_owner_pair()
        self.assertEqual(role_rows, published_rows)
        self.assertTrue(all(row["complete_flag"] == 1 for row in role_rows.values()))
        receipt_rows = self._task_reward_receipts()
        self.assertEqual(len(receipt_rows), len(task_ids))
        expected_keys = {
            canonical(["task_reward_permanent", ident, "forever"]).decode("ascii")
            for ident in task_ids
        }
        self.assertEqual({row[0] for row in receipt_rows}, expected_keys)
        self.assertNotEqual(self._snapshot(), before_claim)

        claimed = self._snapshot()
        self._cold()
        self.assertEqual(self._snapshot(), claimed)
        self.assertEqual(self._task_reward_receipts(), receipt_rows)
        duplicate, _duplicate_frames, _ = self._call(28010, {"id": min(task_ids)})
        self.assertEqual(duplicate["result"], 0)
        self.assertEqual(duplicate.get("reward_list", []), [])
        self.assertEqual(self._snapshot(), claimed)
        self.assertEqual(self._task_reward_receipts(), receipt_rows)


if __name__ == "__main__":
    import unittest

    unittest.main()
