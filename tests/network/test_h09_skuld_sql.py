"""Skuld natural RPC route and synthetic battle reports through disposable SQLite.

Battle outcomes here are synthetic opcode-132 ModeReports submitted to the real
in-process BattleEndpoint. This is SQL/RPC integration evidence, not native
client gameplay evidence.
"""
from collections import Counter
from copy import deepcopy
from itertools import count
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h07_account_snapshot as account
from v5_server.business import h08_profile
from v5_server.business import h08_activity_point_rewards as point_owner
from v5_server.business import h09_skuld as engine
from v5_server.business import h09_skuld_data as data
from v5_server.business import h09_skuld_projector as mode
from v5_server.business import h09_skuld_shared_progress as skuld_tasks
from v5_server.business.h07_gear_rpc import ReplayCheckpoint
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h08_battle_session import BattleSessions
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
                      dead_count=0, enemy_dead_num=1, battle_id=None,
                      player_id=None):
    packed_ids = b"".join(_varint(value) for value in (80, 88))
    packed_values = b"".join(_varint(value) for value in (1, 1))
    nested = _varint_field(2, elapsed_ms)
    nested += _varint_field(3, dead_count)
    nested += _bytes_field(14, packed_ids)
    nested += _bytes_field(15, packed_values)
    nested += _varint_field(11, enemy_dead_num)
    return (
        _varint_field(1, session.battle_id if battle_id is None else battle_id)
        + _varint_field(2, session.player_id if player_id is None else player_id)
        + _varint_field(3, outcome)
        + _bytes_field(4, nested)
    )


class SkuldSqlTests(TestCase):
    def setUp(self):
        self.fx = _borrow_policy10_fixture(self)
        self._battle_ids = count(2**40)
        self._attach_battle_runtime()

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

    def _skuld_projector(self):
        return self.fx.plan._sqlite_runtime.role_state.get("gear_projectors", {}).get(
            mode.REPLAY_KEY,
        )

    def _skuld_state(self):
        projector = self._skuld_projector()
        return None if projector is None else projector.private_state_dto()

    def _first_receipts(self):
        return self.fx.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,family,input_sha256,source_seq,origin,result_payload "
            "FROM claim_receipts WHERE family='skuld_first' ORDER BY receipt_key",
        ).fetchall()

    def _point_receipts(self):
        return self.fx.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,family,input_sha256,source_seq,origin,result_payload "
            "FROM claim_receipts WHERE family='skuld_point' ORDER BY receipt_key",
        ).fetchall()

    @staticmethod
    def _task_rows(owner):
        if owner is None:
            return None
        return {
            ident: deepcopy(owner.tasks[ident])
            for ident in skuld_tasks.SKULD_TASK_IDS
            if ident in owner.tasks
        }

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
            provider_commands={68181, 12119, 60201, 15009, 11001, 24051, 24043, 32009},
            private_projectors=private,
        )
        values.update(overlays)
        values[14009] = own
        return values

    def _snapshot(self):
        runtime = self.fx.plan._sqlite_runtime
        settings = self.fx.plan._settings_store.snapshot()
        store = runtime.store
        role_tasks = runtime.role_state.get("task_projector")
        shared_tasks = runtime.task_state.get("projector")
        point_provider = runtime.role_state.get("gear_projectors", {}).get(
            point_owner.REPLAY_KEY,
        )
        return {
            "summary": self.fx.auth.summary(self.fx.plan),
            "settings_revision": settings["revision"],
            "role_transaction_count": len(settings["role_transactions"]),
            "commit_id": store.commit_id,
            "frontier": {name: head.count for name, head in store.heads.items()},
            "skuld_state": self._skuld_state(),
            "point_provider": (None if point_provider is None
                               else deepcopy(point_provider._provider)),
            "wallet": deepcopy(self.fx._wallet_balances()),
            "first_receipts": self._first_receipts(),
            "point_receipts": self._point_receipts(),
            "role_tasks": self._task_rows(role_tasks),
            "shared_tasks": self._task_rows(shared_tasks),
        }

    def _common(self, node_id, *, dest=None, activity_id=None, hero_ids=None):
        config = data.CONTRACT["nodes"][str(node_id)]
        real_id = int(config["param"])
        ids = ([int(pair[1]) for pair in data.NATIVE_BATTLES[real_id]["hero_list"]
                if int(pair[0]) != 0] if hero_ids is None else list(hero_ids))
        return {
            "type": 602,
            "dest": node_id if dest is None else dest,
            "activity_id": engine.ACTIVITY_ID if activity_id is None else activity_id,
            "battle_times": 1,
            "index": 0,
            "battle_vs": 305,
            "cooperate_unique_skill_id": 0,
            "cooperate_unique_skill_level": 1,
            "hero_list": [{"hero_id": ident, "hero_type": 2, "owner_id": 0}
                          for ident in ids],
            "mimir_info": [{"mimir_id": 0, "hero_id": 0}],
            "opts": [],
        }

    def _enter_story(self, node_id):
        real_id = int(data.CONTRACT["nodes"][str(node_id)]["param"])
        response, frames, request = self._call(54034, {
            "stage_id": real_id,
            "activity_id": 0,
        })
        self.assertEqual(response["result"], 0)
        self.assertEqual(request.command, 54034)
        self.assertEqual([row.command for row in frames if row.command in (54035, 24051)],
                         [54035])
        session = self.fx.plan._battle_sessions.current()
        self.assertIsNotNone(session)
        self.assertEqual(session.mode, "skuld_story")
        self.assertEqual(session.stage_id, real_id)
        self.assertEqual(session.wire_dest, node_id)
        self.assertEqual(session.hero_ids, ())
        reply = self._notification(
            frames, 54035, self.fx.plan._codec, "p54_pb.sc_54035",
        )
        self.assertEqual(reply, {"result": 0, "battle_id": session.battle_id})
        return session, frames

    def _enter_normal(self, node_id, *, common=None):
        request = {
            "common_info": self._common(node_id) if common is None else common,
            "is_restarted_battle": 0,
        }
        response, frames, _frame = self._call(54030, request)
        self.assertEqual(response["result"], 0)
        self.assertTrue({54031, 54003, 54007} <= {row.command for row in frames})
        self.assertNotIn(24051, [row.command for row in frames])
        session = self.fx.plan._battle_sessions.current()
        self.assertIsNotNone(session)
        real_id = int(data.CONTRACT["nodes"][str(node_id)]["param"])
        expected = tuple(
            int(pair[1])
            for pair in data.NATIVE_BATTLES[real_id]["hero_list"]
            if int(pair[0]) != 0
        )
        self.assertEqual(session.mode, "skuld")
        self.assertEqual(session.stage_id, real_id)
        self.assertEqual(session.wire_dest, node_id)
        self.assertEqual(session.hero_ids, expected)
        self.assertEqual(session.battle_times, 1)
        start = self._notification(
            frames, 54007, self.fx.plan._codec, "p54_pb.sc_54007",
        )["battle_start"]
        self.assertEqual(int(start["battle_id"]), session.battle_id)
        self.assertEqual(int(start["battle_server_port"]), 32100)
        player = self._notification(
            frames, 54003, self.fx.plan._codec, "p54_pb.sc_54003",
        )
        hero_rows = player["player_info"]["player_battle_info"]["hero_list"]
        self.assertEqual([row["hero_base_info"]["id"] for row in hero_rows], list(expected))
        return session, frames

    def _ready(self, session, *, key=None, peer=None, player_id=None, battle_id=None):
        key = ("skuld-synthetic-peer", session.battle_id) if key is None else key
        peer = SimpleNamespace(ready=False) if peer is None else peer
        body = (_varint_field(1, session.player_id if player_id is None else player_id)
                + _varint_field(2, session.battle_id if battle_id is None else battle_id))
        replies = self.endpoint._application(key, peer, AppFrame(1, 130, body, rpc_id=1))
        self.assertTrue(any(row.opcode == 125 for row in replies))
        self.assertTrue(peer.ready)
        return key, peer

    def _report(self, session, *, key, peer, outcome=1, elapsed_ms=120000):
        body = _mode_report_body(session, outcome=outcome, elapsed_ms=elapsed_ms)
        replies = self.endpoint._application(key, peer, AppFrame(1, 132, body, rpc_id=2))
        self.assertTrue(any(row.opcode == 134 for row in replies))
        self.assertIsNotNone(session.report)
        self.assertEqual(session.report.outcome, outcome)
        return session.report

    def _settle(self, session):
        return self._call(54032, {"battle_id": session.battle_id})

    def _clear_story(self, node_id):
        session, _frames = self._enter_story(node_id)
        response, frames, _request = self._settle(session)
        self.assertEqual(response["result"], 0)
        self._notification(frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033")
        return frames

    def _clear_normal(self, node_id, *, outcome=1):
        session, _frames = self._enter_normal(node_id)
        key, peer = self._ready(session)
        self._report(session, key=key, peer=peer, outcome=outcome)
        response, frames, _request = self._settle(session)
        self.assertEqual(response["result"], 0)
        return session, frames

    def _clear_puzzle(self, node_id):
        response, frames, _request = self._call(24054, {
            "id": node_id,
            "activity_id": engine.ACTIVITY_ID,
        })
        self.assertEqual(response["result"], 0)
        self.assertNotIn(24051, [row.command for row in frames])
        return response, frames

    @staticmethod
    def _natural_order(cleared=()):
        nodes = data.CONTRACT["nodes"]
        known = set(cleared)
        remaining = {int(ident): row for ident, row in nodes.items()
                     if int(ident) not in known}
        order = []
        while remaining:
            ready = sorted(
                (ident for ident, row in remaining.items()
                 if all(pre_id in known for pre_id in row["pre_id"])),
                key=lambda ident: (remaining[ident]["section"], ident),
            )
            if not ready:
                raise AssertionError(f"stalled natural Skuld route: {sorted(remaining)}")
            ident = ready[0]
            order.append(ident)
            known.add(ident)
            del remaining[ident]
        return order

    def _assert_archive_delta(self, frames, before_state, after_state):
        known_archives = {int(ident) for ident in data.CONTRACT["archives"]}
        if before_state is None:
            before_archives = set(self._notification(
                self.fx.init_frames, 24043, self.fx.plan._codec, "p24_pb.sc_24043",
            )["plot_list"]) & known_archives
        else:
            before_archives = set(engine.archive_ids(before_state))
        expected = sorted(
            set(engine.archive_ids(after_state)) - before_archives,
        )
        notes = [row for row in frames if row.command == 24045]
        if expected:
            self.assertEqual(len(notes), 1)
            payload = self._notification(
                frames, 24045, self.fx.plan._codec, "p24_pb.sc_24045",
            )
            self.assertEqual(payload, {"plot_list": expected})
        else:
            self.assertEqual(notes, [])
        self.assertNotIn(24043, [row.command for row in frames])
        self.assertNotIn(24051, [row.command for row in frames])

    def _assert_task_owners(self, baseline_limited):
        runtime = self.fx.plan._sqlite_runtime
        role_rows = self._task_rows(runtime.role_state.get("task_projector"))
        shared_rows = self._task_rows(runtime.task_state.get("projector"))
        self.assertEqual(role_rows, shared_rows)
        self.assertFalse(set(role_rows or {}) & skuld_tasks.LIMITED_TASK_IDS)
        self.assertFalse(set(role_rows or {}) - baseline_limited)

    def _clear_natural_node(self, node_id):
        row = data.CONTRACT["nodes"][str(node_id)]
        expected = [{"id": int(item_id), "num": int(amount)}
                    for item_id, amount in row["rewards"]]
        before_state = deepcopy(self._skuld_state())
        if row["type"] == 2:
            response, frames = self._clear_puzzle(node_id)
            self.assertEqual(response, {"result": 0, "reward_list": expected})
            self.assertEqual([item.command for item in frames].count(24055), 1)
        else:
            real_id = int(row["param"])
            story = data.NATIVE_BATTLES[real_id]["tag"] == 2
            if story:
                frames = self._clear_story(node_id)
            else:
                session, frames = self._clear_normal(node_id)
                self.assertEqual(session.stage_id, real_id)
            result = self._notification(
                frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
            )["battle_result"]
            self.assertEqual(result["result"], 1)
            self.assertEqual(result["dest"], node_id)
            expected_heroes = ([] if story else [
                int(pair[1]) for pair in data.NATIVE_BATTLES[real_id]["hero_list"]
                if int(pair[0]) != 0
            ])
            self.assertEqual(result.get("hero_id_list", []), expected_heroes)
            self.assertEqual(result["all_drop_list"], [{
                "battle_times": 1,
                "gain_list": expected,
            }])
        after_state = self._skuld_state()
        self.assertEqual(after_state["missions"][str(node_id)], 1)
        if row["type"] == 1:
            self.assertEqual(after_state["recent_report"]["first_reward_status"], "granted")
            self.assertEqual(after_state["recent_report"]["items"], expected)
        self._assert_archive_delta(frames, before_state, after_state)
        return frames

    def _assert_rejected_without_mutation(self, command, request):
        before = self._snapshot()
        response, frames, _frame = self._call(command, request)
        self.assertEqual(response["result"], 2)
        self.assertEqual([row.command for row in frames], [command + 1])
        self.assertEqual(self._snapshot(), before)
        return frames

    def _assert_fault_is_atomic(self, command, request, failure_kind,
                                response_message, outbound_command):
        codec = self.fx.plan._codec
        original_encode = codec.encode
        original_frame = account.encode_server_frame
        if failure_kind == "codec":
            def fail_body(message, payload):
                if message == response_message:
                    raise CodecError(f"injected-skuld-{command}-body")
                return original_encode(message, payload)
            failure = patch.object(codec, "encode", side_effect=fail_body)
        elif failure_kind == "frame":
            def fail_frame(frame):
                if frame.command == outbound_command:
                    raise FramingError(f"injected-skuld-{command}-frame")
                return original_frame(frame)
            failure = patch.object(account, "encode_server_frame", side_effect=fail_frame)
        elif failure_kind == "commit":
            failure = patch.object(
                self.fx.plan._settings_store.backend,
                "commit",
                side_effect=StoreError(f"injected-skuld-{command}-sql"),
            )
        else:
            raise AssertionError(f"unknown failure kind: {failure_kind}")

        before = self._snapshot()
        response = None
        raised = None
        try:
            with failure:
                try:
                    response, _frames, _frame = self._call(command, request)
                except (InitializationError, CodecError, FramingError, StoreError) as error:
                    raised = error
            if response is not None:
                self.assertEqual(response["result"], 2)
            else:
                self.assertIsNotNone(raised)
            self.assertEqual(self._snapshot(), before)
        finally:
            self._reconnect()

    def test_natural_36_node_route_receipts_archives_points_profile_and_cold(self):
        initial_wallet = deepcopy(self.fx._wallet_balances())
        initial_values = self._role_values()
        initial_own = deepcopy(initial_values[14009])
        initial_other_point = deepcopy(initial_values[60201])
        initial_archives = set(initial_values.get(24043, {"plot_list": []})["plot_list"])
        archive_ids = {int(ident) for ident in data.CONTRACT["archives"]}
        other_archives = initial_archives - archive_ids
        initial_owned_heroes = {
            row["hero_base_info"]["id"] for row in initial_own["hero_info_list"]
            if type(row) is dict and type(row.get("hero_base_info")) is dict
        }
        self.assertIn(24051, [row.command for row in self.fx.init_frames])
        self.assertIn(24043, [row.command for row in self.fx.init_frames])
        initial_24051 = self._notification(
            self.fx.init_frames, 24051, self.fx.plan._codec, "p24_pb.sc_24051",
        )
        self.assertEqual(initial_24051["activity_id"], engine.ACTIVITY_ID)
        self.assertEqual(initial_24051["point"], initial_wallet.get(76, 0))

        activities = initial_values[11001]
        parents = [row for row in activities["activity_list"]
                   if row["activity_id"] == skuld_tasks.PARENT_ACTIVITY_ID]
        self.assertLessEqual(len(parents), 1)
        if parents:
            self.assertEqual(parents[0]["state"], 0)
        self.assertFalse(skuld_tasks.limited_context(activities, self.fx.plan._now()))
        baseline_tasks = self._task_rows(
            self.fx.plan._sqlite_runtime.role_state.get("task_projector"),
        ) or {}
        baseline_limited = set(baseline_tasks) & skuld_tasks.LIMITED_TASK_IDS
        self.assertFalse(baseline_limited)

        seen = []
        stories, normals, puzzles = [], [], []
        for node_id in self._natural_order():
            row = data.CONTRACT["nodes"][str(node_id)]
            frames = self._clear_natural_node(node_id)
            seen.append(node_id)
            if row["type"] == 2:
                puzzles.append(node_id)
            elif data.NATIVE_BATTLES[int(row["param"])]["tag"] == 2:
                stories.append(node_id)
            else:
                normals.append(node_id)
            self._assert_task_owners(baseline_limited)

            if row["type"] == 1:
                session = self.fx.plan._battle_sessions.current()
                self.assertIsNotNone(session)
                saved = self._snapshot()
                saved_cached_response = deepcopy(session.response)
                cached, cached_frames, _request = self._settle(session)
                self.assertEqual(cached["result"], 0)
                self.assertEqual([item.command for item in cached_frames], [54033])
                cached_result = self._notification(
                    cached_frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
                )["battle_result"]
                self.assertEqual(cached_result.get("all_drop_list", []), [])
                self.assertEqual(self._snapshot(), saved)
                self.assertEqual(session.response, saved_cached_response)

        self.assertEqual(len(seen), 36)
        self.assertEqual(set(seen), {int(ident) for ident in data.CONTRACT["nodes"]})
        self.assertEqual(len(stories), 14)
        self.assertEqual(normals, [1002, 1006, 1026])
        self.assertEqual(len(puzzles), 19)
        final_state = self._skuld_state()
        self.assertEqual(final_state["pending"], None)
        self.assertEqual(set(final_state["missions"]), {str(ident) for ident in seen})
        self.assertEqual(final_state["next_attempt"], 18)
        self.assertEqual(set(engine.archive_ids(final_state)), archive_ids)
        final_values = self._role_values()
        self.assertEqual(final_values[60201], initial_other_point)
        self.assertEqual(final_values[24051]["activity_id"], engine.ACTIVITY_ID)
        self.assertEqual(final_values[24051]["point"], 100)
        self.assertEqual(final_values[24051]["reward_list"], [])
        self.assertEqual(
            set(final_values[24043]["plot_list"]),
            other_archives | archive_ids,
        )
        self.assertEqual(final_values[14009], initial_own)
        final_owned_heroes = {
            row["hero_base_info"]["id"] for row in final_values[14009]["hero_info_list"]
            if type(row) is dict and type(row.get("hero_base_info")) is dict
        }
        self.assertFalse({108501, 220, 218, 1156} & final_owned_heroes)
        before_point_claims = deepcopy(self.fx._wallet_balances())
        self.assertEqual(before_point_claims.get(76, 0) - initial_wallet.get(76, 0), 100)
        expected_route_wallet = Counter(initial_wallet)
        for node_id in seen:
            for item_id, amount in data.CONTRACT["nodes"][str(node_id)]["rewards"]:
                expected_route_wallet[int(item_id)] += int(amount)
        for item_id in set(before_point_claims) | set(expected_route_wallet):
            self.assertEqual(
                before_point_claims.get(item_id, 0),
                expected_route_wallet.get(item_id, 0),
                f"unexpected route wallet delta for item {item_id}",
            )
        for currency in (4, 40102):
            self.assertEqual(before_point_claims.get(currency, 0), initial_wallet.get(currency, 0))

        save_id = final_state["save_id"]
        expected_first_keys = {
            canonical(["skuld-first-v1", save_id, node_id]).decode("ascii")
            for node_id in seen
        }
        first_rows = self._first_receipts()
        self.assertEqual({row[0] for row in first_rows}, expected_first_keys)
        self.assertEqual(len(first_rows), 36)
        self.assertTrue(all(row[1] == "skuld_first" for row in first_rows))
        receipts_by_key = {row[0]: json.loads(row[5]) for row in first_rows}
        for node_id in seen:
            key = canonical(["skuld-first-v1", save_id, node_id]).decode("ascii")
            rewards = [{"id": int(item), "num": int(num)}
                       for item, num in data.CONTRACT["nodes"][str(node_id)]["rewards"]]
            self.assertEqual(receipts_by_key[key], {"items": rewards})

        # One repeatable puzzle increments times but cannot mint a second first-clear grant.
        repeated_puzzle = 1003
        before_repeat = self._snapshot()
        repeated, repeated_frames = self._clear_puzzle(repeated_puzzle)
        self.assertEqual(repeated["result"], 0)
        self.assertEqual(repeated.get("reward_list", []), [])
        self.assertEqual([row.command for row in repeated_frames], [24055])
        after_repeat = self._snapshot()
        self.assertEqual(len(after_repeat["first_receipts"]), 36)
        self.assertEqual(after_repeat["wallet"], before_repeat["wallet"])
        self.assertEqual(
            after_repeat["skuld_state"]["missions"][str(repeated_puzzle)],
            before_repeat["skuld_state"]["missions"][str(repeated_puzzle)] + 1,
        )

        for mark in range(1, 11):
            marked, frames, _request = self._call(24052, {
                "key": mark,
                "activity_id": engine.ACTIVITY_ID,
            })
            self.assertEqual(marked["result"], 0)
            self.assertNotIn(24051, [row.command for row in frames])
        self.assertEqual(self._skuld_state()["marks"], list(range(1, 11)))
        before_duplicate_mark = self._snapshot()
        duplicate_mark, duplicate_mark_frames, _request = self._call(24052, {
            "key": 10,
            "activity_id": engine.ACTIVITY_ID,
        })
        self.assertEqual(duplicate_mark["result"], 0)
        self.assertEqual([row.command for row in duplicate_mark_frames], [24053])
        self.assertEqual(self._snapshot(), before_duplicate_mark)

        reward_ids = list(range(32120101, 32120111))
        expected_point_items = Counter()
        for reward_id in reward_ids:
            for item_id, amount in data.POINT_REWARDS[reward_id]["reward_item_list"]:
                expected_point_items[int(item_id)] += int(amount)
        expected_point_list = [
            {"id": item_id, "num": amount}
            for item_id, amount in sorted(expected_point_items.items())
        ]
        claimed, claim_frames, _request = self._call(60054, {
            "point_reward_id_list": reward_ids,
        })
        self.assertEqual(claimed, {"result": 0, "reward_list": expected_point_list})
        self.assertIn(60107, [row.command for row in claim_frames])
        self.assertIn(17023, [row.command for row in claim_frames])
        self.assertNotIn(24043, [row.command for row in claim_frames])
        self.assertNotIn(24051, [row.command for row in claim_frames])
        point_note = self._notification(
            claim_frames, 60107, self.fx.plan._codec, "p60_pb.sc_60107",
        )
        self.assertEqual(point_note["reward_info_list"], reward_ids)
        self.assertEqual(self.fx._wallet_balances().get(76, 0), before_point_claims.get(76, 0))
        expected_point_keys = {
            canonical(["skuld-point-v1", save_id, reward_id]).decode("ascii")
            for reward_id in reward_ids
        }
        point_rows = self._point_receipts()
        self.assertEqual({row[0] for row in point_rows}, expected_point_keys)
        self.assertEqual(len(point_rows), 10)
        self.assertTrue(all(row[1] == "skuld_point" for row in point_rows))

        point_values = self._role_values()
        self.assertEqual(point_values[60201], initial_other_point)
        self.assertEqual(point_values[24051]["point"], 100)
        self.assertEqual(point_values[24051]["reward_list"], reward_ids)
        profile = point_values[32009]
        self.assertIn(2200015, {row["id"] for row in profile["icon_list"]})
        self.assertTrue({3051, 3052, 3053, 3054, 3055} <= set(profile["all_sticker_list"]))
        self.assertIn(4007, profile["all_background_list"])
        materials = point_values[17009]["material_list"]
        self.assertTrue({91006, 91007, 91008, 91009} <= {row["id"] for row in materials})

        # The real profile owner can select assets after Skuld's grant and retain them across Skuld writes.
        self.assertEqual(h08_profile.RPC_SPECS[32012][1:4], (
            "p32_pb.cs_32012", "p32_pb.sc_32013", {"sign"},
        ))
        self.assertEqual(h08_profile.RPC_SPECS[32032][1:4], (
            "p32_pb.cs_32032", "p32_pb.sc_32033", {"icon_id"},
        ))
        sign_reply, _sign_frames, _request = self._call(32012, {"sign": "Skuld SQL profile"})
        self.assertEqual(sign_reply["result"], 0)
        icon_reply, _icon_frames, _request = self._call(32032, {"icon_id": 2200015})
        self.assertEqual(icon_reply["result"], 0)
        updated_profile = self._role_values()[32009]
        self.assertEqual(updated_profile["sign"], "Skuld SQL profile")
        self.assertEqual(updated_profile["icon"], 2200015)

        # Mark and repeat-entry after profile ownership changes must not restore an older 32009 snapshot.
        marked, _frames, _request = self._call(24052, {
            "key": 1,
            "activity_id": engine.ACTIVITY_ID,
        })
        self.assertEqual(marked["result"], 0)
        repeated_story = self._clear_story(1001)
        replay_result = self._notification(
            repeated_story, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        self.assertEqual(replay_result.get("all_drop_list", []), [])
        self.assertEqual(self._role_values()[60201], initial_other_point)
        profile_after_reentry = self._role_values()[32009]
        self.assertEqual(profile_after_reentry["sign"], "Skuld SQL profile")
        self.assertEqual(profile_after_reentry["icon"], 2200015)

        before_cold = self._snapshot()
        backend_type = type(self.fx.plan._settings_store.backend)
        original_read_history = backend_type.read_history
        history_reads = []

        def guarded_read_history(store, head, offset, limit):
            history_reads.append((head.stream, offset, limit, head.count))
            if limit != 1 or offset != head.count - 1:
                raise AssertionError(
                    "Skuld cold replay read a committed history prefix: "
                    f"{head.stream} offset={offset} limit={limit} count={head.count}"
                )
            return original_read_history(store, head, offset, limit)

        original_fingerprint = ReplayCheckpoint._fingerprint

        def guarded_fingerprint(value):
            caller = __import__("inspect").currentframe().f_back.f_code.co_name
            if caller == "restore" and isinstance(value, (list, HistoryView)):
                raise AssertionError("Skuld cold replay fingerprinted a materialized prefix")
            return original_fingerprint(value)

        last_session = self.fx.plan._battle_sessions.current()
        with (
            patch.object(backend_type, "read_history", new=guarded_read_history),
            patch.object(HistoryView, "__iter__", side_effect=AssertionError(
                "Skuld cold replay iterated committed HistoryView",
            )),
            patch.object(ReplayCheckpoint, "_fingerprint", staticmethod(guarded_fingerprint)),
        ):
            self._cold()
        self.assertEqual(self._snapshot(), before_cold)
        self.assertLessEqual(len(history_reads), 3)
        metrics = self.fx.plan._settings_store.backend.metrics
        self.assertLessEqual(metrics["history_rows_read"], 3)
        self.assertEqual(metrics["records_written"], 0)
        for stream, offset, limit, head_count in history_reads:
            self.assertIn(stream, ("login", "role"))
            self.assertEqual((offset, limit), (head_count - 1, 1))
        self.assertIsNone(self.fx.plan._battle_sessions.current())
        stale, _frames, _request = self._settle(last_session)
        self.assertEqual(stale["result"], 2)
        self.assertEqual(self._snapshot(), before_cold)
        cold_init = [row.command for row in self.fx.init_frames]
        self.assertIn(24051, cold_init)
        self.assertIn(24043, cold_init)
        cold_archives = self._notification(
            self.fx.init_frames, 24043, self.fx.plan._codec, "p24_pb.sc_24043",
        )["plot_list"]
        self.assertEqual(set(cold_archives), other_archives | archive_ids)

        before_duplicate_claim = self._snapshot()
        assets_before_duplicate = self._role_values()
        duplicate_claim, _frames, _request = self._call(60054, {
            "point_reward_id_list": reward_ids,
        })
        self.assertEqual(duplicate_claim["result"], 2)
        self.assertEqual(self._snapshot(), before_duplicate_claim)
        assets_after_duplicate = self._role_values()
        self.assertEqual(assets_after_duplicate[32009], assets_before_duplicate[32009])
        self.assertEqual(assets_after_duplicate[17009], assets_before_duplicate[17009])
        self.assertEqual(assets_after_duplicate[60201], initial_other_point)

        # These six collectibles came from the activity's real point claims.
        balance = self.fx.plan._sqlite_runtime.role_state["balances"].get(1, 0)
        suite, _, _ = self._call(32058, {"reward_id_list": [40001]})
        self.assertEqual(suite, {"result": 0, "reward_list": [{"id": 1, "num": 25}]})
        self._cold()
        self.assertEqual(self.fx.plan._sqlite_runtime.role_state["balances"][1], balance + 25)
        profile_after = self._role_values()[32009]
        self.assertIn(40001, profile_after["admitted_suit_reaward_list"])
        for field in ("all_background_list", "all_sticker_list", "icon_list"):
            self.assertEqual(profile_after[field], assets_after_duplicate[32009][field])
        revision = self.fx.plan._sqlite_runtime.store.revision
        self.assertEqual(self._call(32058, {"reward_id_list": [40001]})[0], {"result": 0})
        self.assertEqual(self.fx.plan._sqlite_runtime.store.revision, revision)

    def test_rejections_peer_owner_stale_ack_cold_orphan_and_loss_are_readonly(self):
        self._assert_rejected_without_mutation(54030, {
            "common_info": self._common(1002),
            "is_restarted_battle": 0,
        })
        self._assert_rejected_without_mutation(54030, {
            "common_info": self._common(1001, activity_id=0),
            "is_restarted_battle": 0,
        })
        normal_resource = int(data.CONTRACT["nodes"]["1002"]["param"])
        self._assert_rejected_without_mutation(54034, {
            "stage_id": normal_resource,
            "activity_id": 0,
        })
        self._assert_rejected_without_mutation(54034, {
            "stage_id": 4031170,
            "activity_id": 0,
        })
        self._assert_rejected_without_mutation(54030, {
            "common_info": self._common(1001, dest=4031170),
            "is_restarted_battle": 0,
        })
        self._assert_rejected_without_mutation(24052, {
            "key": 11,
            "activity_id": engine.ACTIVITY_ID,
        })
        self._assert_rejected_without_mutation(24052, {
            "key": 1,
            "activity_id": engine.ACTIVITY_ID + 1,
        })
        self._assert_rejected_without_mutation(24054, {
            "id": 1003,
            "activity_id": engine.ACTIVITY_ID,
        })
        self._assert_rejected_without_mutation(24054, {
            "id": 1003,
            "activity_id": engine.ACTIVITY_ID + 1,
        })
        self._assert_rejected_without_mutation(60054, {
            "point_reward_id_list": [32120101, 32120102],
        })
        self._assert_rejected_without_mutation(60054, {
            "point_reward_id_list": [32120101, 99999999],
        })

        stale_source = self.fx.game._highest_server_index
        probe_before = self._snapshot()
        probe, _probe_frames, _probe_request = self._call(
            60054,
            {"point_reward_id_list": [32120101]},
            server_index=stale_source,
        )
        self.assertEqual(probe["result"], 2)
        self.assertEqual(self._snapshot(), probe_before)
        before_stale = self._snapshot()
        self.fx.index += 1
        stale_frame = ClientFrame(
            54030,
            self.fx.index,
            stale_source - 1,
            self.fx.plan._codec.encode("p54_pb.cs_54030", {
                "common_info": self._common(1001),
                "is_restarted_battle": 0,
            }),
            8,
        )
        with self.assertRaisesRegex(InitializationError, "invalid-server-acknowledgement"):
            self.fx.handle(decode_client_frame(encode_client_frame(stale_frame)))
        self.assertEqual(self._snapshot(), before_stale)
        self.assertIsNone(self.fx.plan._battle_sessions.current())
        self._reconnect()

        self._clear_story(1001)
        session, _entry_frames = self._enter_normal(1002)
        pending_before = deepcopy(self._skuld_state()["pending"])
        before_bad_bid = self._snapshot()
        bad_bid, _frames, _request = self._call(54032, {
            "battle_id": session.battle_id + 1,
        })
        self.assertEqual(bad_bid["result"], 2)
        self.assertEqual(self._snapshot(), before_bad_bid)
        self.assertIs(self.fx.plan._battle_sessions.current(), session)

        other_game, _other_broker = self.fx.auth.authenticate(
            self.fx.plan, self.fx.session,
        )
        self.addCleanup(other_game.close)
        other_init = other_game.handle(ClientFrame(10200, 0, 0, b"", 8))
        other_game.responses_sent(other_init)
        other_request = ClientFrame(
            54032,
            1,
            other_game._highest_server_index,
            self.fx.plan._codec.encode("p54_pb.cs_54032", {
                "battle_id": session.battle_id,
            }),
            8,
        )
        before_foreign_owner = self._snapshot()
        other_frames = other_game.handle(other_request)
        other_game.responses_sent(other_frames)
        other_reply_frame = next(row for row in other_frames if row.command == 54033)
        other_reply = self.fx.plan._codec.decode(
            "p54_pb.sc_54033", other_reply_frame.body,
        )
        self.assertEqual(other_reply["result"], 2)
        self.assertEqual(self._snapshot(), before_foreign_owner)
        self.assertIsNone(session.report)

        before_bad_ready = self._snapshot()
        wrong_peer = SimpleNamespace(ready=False)
        wrong_ready_body = (
            _varint_field(1, session.player_id)
            + _varint_field(2, session.battle_id + 1)
        )
        with self.assertRaises(ValueError):
            self.endpoint._application(
                ("wrong-bid-peer", session.battle_id),
                wrong_peer,
                AppFrame(1, 130, wrong_ready_body, rpc_id=1),
            )
        self.assertFalse(wrong_peer.ready)
        self.assertEqual(self._snapshot(), before_bad_ready)

        key, peer = self._ready(session)
        before_foreign_peer = self._snapshot()
        with self.assertRaises(ValueError):
            self.endpoint._application(
                ("foreign-peer", session.battle_id),
                SimpleNamespace(ready=True),
                AppFrame(1, 132, _mode_report_body(session), rpc_id=2),
            )
        self.assertEqual(self._snapshot(), before_foreign_peer)
        self.assertIsNone(session.report)
        self.assertEqual(self._skuld_state()["pending"], pending_before)

        old_session = session
        old_attempt = pending_before["attempt"]
        old_bid = pending_before["bid"]
        before_cold = self._snapshot()
        self._cold()
        self.assertEqual(self._snapshot(), before_cold)
        self.assertIsNone(self.fx.plan._battle_sessions.current())
        stale, _frames, _request = self._settle(old_session)
        self.assertEqual(stale["result"], 2)
        self.assertEqual(self._snapshot(), before_cold)

        replacement, _frames = self._enter_normal(1002)
        replacement_pending = self._skuld_state()["pending"]
        self.assertEqual(replacement_pending["attempt"], old_attempt + 1)
        self.assertNotEqual(replacement_pending["bid"], old_bid)
        self.assertEqual(replacement_pending["bid"], replacement.battle_id)
        replacement_key, replacement_peer = self._ready(replacement)
        before_stale_report = self._snapshot()
        with self.assertRaises(ValueError):
            self.endpoint._application(
                replacement_key,
                replacement_peer,
                AppFrame(1, 132,
                         _mode_report_body(replacement, battle_id=old_session.battle_id),
                         rpc_id=2),
            )
        self.assertEqual(self._snapshot(), before_stale_report)
        self.assertIsNone(replacement.report)

        before_loss_wallet = deepcopy(self.fx._wallet_balances())
        before_loss_receipts = self._first_receipts()
        self._report(replacement, key=replacement_key, peer=replacement_peer, outcome=3)
        loss, loss_frames, _request = self._settle(replacement)
        self.assertEqual(loss["result"], 0)
        loss_result = self._notification(
            loss_frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        self.assertEqual(loss_result["result"], 3)
        self.assertEqual(loss_result["dest"], 1002)
        self.assertEqual(loss_result.get("all_drop_list", []), [])
        after_loss = self._skuld_state()
        self.assertNotIn("1002", after_loss["missions"])
        self.assertIsNone(after_loss["pending"])
        self.assertEqual(after_loss["recent_report"]["first_reward_status"], "none")
        self.assertEqual(after_loss["recent_report"]["items"], [])
        self.assertEqual(self.fx._wallet_balances(), before_loss_wallet)
        self.assertEqual(self._first_receipts(), before_loss_receipts)

    def test_body_frame_commit_faults_on_entry_settlement_puzzle_and_point_retry_once(self):
        self._clear_story(1001)
        entry_request = {
            "common_info": self._common(1002),
            "is_restarted_battle": 0,
        }
        for failure_kind in ("codec", "frame", "commit"):
            self._assert_fault_is_atomic(
                54030, entry_request, failure_kind, "p54_pb.sc_54003", 54007,
            )

        # Every failed entry is retried from an authenticated game connection; the same
        # natural node remains open and the successful request creates its first pending lease.
        session, _frames = self._enter_normal(1002)
        key, peer = self._ready(session)
        self._report(session, key=key, peer=peer)
        for failure_kind in ("codec", "frame", "commit"):
            self._assert_fault_is_atomic(
                54032,
                {"battle_id": session.battle_id},
                failure_kind,
                "p54_pb.sc_54033",
                54033,
            )
            session, _frames = self._enter_normal(1002)
            key, peer = self._ready(session)
            self._report(session, key=key, peer=peer)

        settled, settle_frames, _request = self._settle(session)
        self.assertEqual(settled["result"], 0)
        settle_result = self._notification(
            settle_frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        self.assertEqual(settle_result["result"], 1)
        self.assertEqual(self._skuld_state()["missions"]["1002"], 1)

        puzzle_request = {"id": 1003, "activity_id": engine.ACTIVITY_ID}
        for failure_kind in ("codec", "frame", "commit"):
            self._assert_fault_is_atomic(
                24054, puzzle_request, failure_kind, "p24_pb.sc_24055", 24055,
            )
        puzzle, puzzle_frames = self._clear_puzzle(1003)
        self.assertEqual(puzzle["result"], 0)
        self.assertEqual(self._skuld_state()["missions"]["1003"], 1)

        cleared = {int(ident) for ident in self._skuld_state()["missions"]}
        for node_id in self._natural_order(cleared):
            if node_id > 1030:
                break
            self._clear_natural_node(node_id)
            cleared.add(str(node_id))
        self.assertEqual(self.fx._wallet_balances().get(76, 0), 100)

        point_request = {"point_reward_id_list": [32120101]}
        for failure_kind in ("codec", "frame", "commit"):
            self._assert_fault_is_atomic(
                60054, point_request, failure_kind, "p60_pb.sc_60055", 60055,
            )
        claimed, claim_frames, _request = self._call(60054, point_request)
        expected_reward = [
            {"id": int(item), "num": int(amount)}
            for item, amount in data.POINT_REWARDS[32120101]["reward_item_list"]
        ]
        expected_reward.sort(key=lambda row: row["id"])
        self.assertEqual(claimed, {"result": 0, "reward_list": expected_reward})
        self.assertIn(60107, [row.command for row in claim_frames])
        self.assertEqual(len(self._point_receipts()), 1)


if __name__ == "__main__":
    import unittest

    unittest.main()
