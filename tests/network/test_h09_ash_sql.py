"""Ash type89 natural RPC and synthetic reports through disposable SQLite.

Every combat result below is a synthetic opcode-132 ModeReport submitted to
the real in-process BattleEndpoint. This is SQL/RPC integration evidence, not
native-client gameplay evidence.
"""
from copy import deepcopy
from itertools import count
import inspect
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h07_account_snapshot as account
from v5_server.business import h08_activity_point_reward_rules as point_rules
from v5_server.business import h08_activity_point_rewards as point_owner
from v5_server.business import h09_ash as engine
from v5_server.business import h09_ash_data as data
from v5_server.business import h09_ash_shared_progress as ash_tasks
from v5_server.business.h07_gear_rpc import ReplayCheckpoint
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h08_battle_session import BattleSessions
from v5_server.business.h09_history import HistoryView
from v5_server.business.h09_sqlite_store import StoreError, canonical
from v5_server.business import h09_ash_projector as ash_mode
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_wire import AppFrame
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame, FramingError


NORMAL_STAGE_ORDER = tuple(sorted(engine.NORMAL_STAGE_IDS))


class AshSqlTests(TestCase):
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
        package = 54 if command in (54030, 54032) else command // 1000
        self.fx.index += 1
        body = (self.fx.plan._codec.encode(f"p{package}_pb.cs_{command}", request)
                if raw_body is None else raw_body)
        acknowledged = (self.fx.game._highest_server_index
                        if server_index is None else server_index)
        frame = ClientFrame(command, self.fx.index, acknowledged, body, 8)
        frames = self.fx.handle(frame)
        self.fx.game.responses_sent(frames)
        response_frame = next(row for row in frames if row.command == command + 1)
        response = self.fx.plan._codec.decode(
            f"p{package}_pb.sc_{command + 1}", response_frame.body,
        )
        return response, frames, frame

    def _player_id(self):
        return self.fx.game._base._broker._config.user_id

    def _common(self, logical_stage_id, *, opts=None):
        stage = data.CONTRACT["stages"][str(logical_stage_id)]
        return {
            "type": 89,
            "dest": stage["stage_id"],
            "activity_id": engine.ACTIVITY_ID,
            "battle_times": 1,
            "index": 0,
            "battle_vs": 305,
            "cooperate_unique_skill_id": 0,
            "cooperate_unique_skill_level": 1,
            "hero_list": [{
                "hero_id": engine.HERO_REF_ID,
                "hero_type": 2,
                "owner_id": 0,
            }],
            "mimir_info": [{"mimir_id": 0, "hero_id": 0}],
            "opts": [] if opts is None else deepcopy(opts),
        }

    def _enter(self, logical_stage_id, *, common=None):
        request = {
            "common_info": (self._common(logical_stage_id)
                            if common is None else common),
            "is_restarted_battle": 0,
        }
        response, frames, _request = self._call(54030, request)
        self.assertEqual(response["result"], 0)
        commands = {row.command for row in frames}
        self.assertTrue({54031, 54003, 54007} <= commands)
        session = self.fx.plan._battle_sessions.current()
        self.assertIsNotNone(session)
        self.assertEqual(session.mode, "ash_shoot")
        self.assertEqual(session.stage_id, request["common_info"]["dest"])
        self.assertEqual(session.hero_ids, (engine.HERO_REF_ID,))
        self.assertEqual(session.battle_times, 1)
        start = self._notification(
            frames, 54007, self.fx.plan._codec, "p54_pb.sc_54007",
        )["battle_start"]
        self.assertEqual(start["result"], 0)
        self.assertEqual(int(start["battle_id"]), session.battle_id)
        self.assertEqual(int(start["battle_server_port"]), 32100)
        player = self._notification(
            frames, 54003, self.fx.plan._codec, "p54_pb.sc_54003",
        )
        trial_rows = player["player_info"]["player_battle_info"]["hero_list"]
        self.assertEqual(
            trial_rows[0]["hero_base_info"]["id"],
            data.TRIAL_DATA["standard"][str(engine.HERO_REF_ID)]["id"],
        )
        return session, frames

    @staticmethod
    def _varint(value):
        result = bytearray()
        while value >= 0x80:
            result.append((value & 0x7F) | 0x80)
            value >>= 7
        result.append(value)
        return bytes(result)

    @classmethod
    def _varint_field(cls, number, value):
        return cls._varint(number << 3) + cls._varint(value)

    @classmethod
    def _bytes_field(cls, number, value):
        return (cls._varint((number << 3) | 2)
                + cls._varint(len(value)) + value)

    @classmethod
    def _mode_report_body(cls, session, *, outcome=1, elapsed_ms=120000,
                          dead_count=0, enemy_dead_num=1, battle_id=None,
                          player_id=None):
        stat_ids = (80, 88)
        stat_values = (1, 1)
        packed_ids = b"".join(cls._varint(value) for value in stat_ids)
        packed_values = b"".join(cls._varint(value) for value in stat_values)
        nested = cls._varint_field(2, elapsed_ms)
        nested += cls._varint_field(3, dead_count)
        nested += cls._bytes_field(14, packed_ids)
        nested += cls._bytes_field(15, packed_values)
        if enemy_dead_num is not None:
            nested += cls._varint_field(11, enemy_dead_num)
        return (
            cls._varint_field(
                1, session.battle_id if battle_id is None else battle_id,
            )
            + cls._varint_field(
                2, session.player_id if player_id is None else player_id,
            )
            + cls._varint_field(3, outcome)
            + cls._bytes_field(4, nested)
        )

    def _udp_ready(self, session, *, key=None, peer=None):
        key = ("ash-synthetic-peer", session.battle_id) if key is None else key
        peer = SimpleNamespace(ready=False) if peer is None else peer
        body = (self._varint_field(1, session.player_id)
                + self._varint_field(2, session.battle_id))
        replies = self.endpoint._application(
            key, peer, AppFrame(1, 130, body, rpc_id=1),
        )
        self.assertTrue(any(row.opcode == 125 for row in replies))
        self.assertTrue(peer.ready)
        return key, peer

    def _udp_report(self, session, *, key, peer, outcome=1, dead_count=0,
                    enemy_dead_num=1, body=None):
        raw = (self._mode_report_body(
            session, outcome=outcome, dead_count=dead_count,
            enemy_dead_num=enemy_dead_num,
        ) if body is None else body)
        replies = self.endpoint._application(
            key, peer, AppFrame(1, 132, raw, rpc_id=2),
        )
        self.assertTrue(any(row.opcode == 134 for row in replies))
        self.assertIsNotNone(session.report)
        return session.report

    def _settle(self, session):
        return self._call(54032, {"battle_id": session.battle_id})

    @staticmethod
    def _notification(frames, command, codec, message):
        row = next((item for item in frames if item.command == command), None)
        if row is None:
            raise AssertionError(
                f"missing notification {command}; got {[item.command for item in frames]}"
            )
        return codec.decode(message, row.body)

    def _projector(self):
        return self.fx.plan._sqlite_runtime.role_state["gear_projectors"].get(
            ash_mode.REPLAY_KEY,
        )

    def _ash_state(self):
        projector = self._projector()
        return None if projector is None else projector.private_state_dto()

    def _wallet(self):
        return deepcopy(self.fx._wallet_balances())

    def _ash_receipts(self):
        backend = self.fx.plan._settings_store.backend
        return backend._conn.execute(
            "SELECT receipt_key,family,input_sha256,source_seq,origin,result_payload "
            "FROM claim_receipts WHERE family='ash_first' ORDER BY receipt_key",
        ).fetchall()

    @staticmethod
    def _task_rows(owner):
        if owner is None:
            return None
        return {
            ident: deepcopy(owner.tasks[ident])
            for ident in ash_tasks.RESIDENT_TASK_IDS | ash_tasks.LIMITED_TASK_IDS
            if ident in owner.tasks
        }

    def _task_snapshots(self):
        runtime = self.fx.plan._sqlite_runtime
        return {
            "role": self._task_rows(runtime.role_state.get("task_projector")),
            "shared": self._task_rows(runtime.task_state.get("projector")),
            "role_level": getattr(runtime.role_state.get("task_projector"), "user_level", None),
            "shared_level": getattr(runtime.task_state.get("projector"), "user_level", None),
        }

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
            "ash_state": self._ash_state(),
            "point_provider": (None if points is None
                               else deepcopy(points._provider)),
            "wallet": self._wallet(),
            "ash_receipts": self._ash_receipts(),
            "tasks": self._task_snapshots(),
        }

    def _role_values(self):
        from v5_server.business.h07_gear_rpc import preview_values_with_balances

        settings = self.fx.plan._settings_store.snapshot()
        now = self.fx.plan._now()
        values = self.fx.plan._role_replay_values(settings, now)
        _day, _days, balances, sources = self.fx.plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        overlays, private = {}, {ash_mode.REPLAY_KEY: None}
        values = preview_values_with_balances(values, balances, sources)
        own, _balances, _sources, _rewards = self.fx.plan._role_projection(
            now, settings, balances, sources, provider_overlays=overlays,
            provider_commands={68181, 12119, 60201, 15009, 11001},
            private_projectors=private,
        )
        values.update(overlays)
        values[14009] = own
        return values

    def _assert_entry_rejected_without_mutation(self, common):
        before = self._snapshot()
        response, _frames, _request = self._call(54030, {
            "common_info": common,
            "is_restarted_battle": 0,
        })
        self.assertEqual(response["result"], 2)
        self.assertEqual(self._snapshot(), before)
        current = self.fx.plan._battle_sessions.current()
        self.assertTrue(current is None or current.settled)

    def _notice(self, notice_id):
        return self._call(12120, {"momotalk": notice_id})

    def _assert_shared_task_owner(self, baseline_limited, baseline_resident):
        rows = self._task_snapshots()
        self.assertIsNotNone(rows["role"])
        self.assertIsNotNone(rows["shared"])
        self.assertEqual(rows["role"], rows["shared"])
        self.assertEqual(rows["role_level"], rows["shared_level"])
        self.assertLessEqual(
            set(rows["role"] or {}) & ash_tasks.LIMITED_TASK_IDS,
            baseline_limited,
            "the closed default activity window must not create limited Ash rows",
        )
        if type(rows["role_level"]) is int and rows["role_level"] < 30:
            self.assertFalse(
                (set(rows["role"] or {}) - baseline_resident)
                & ash_tasks.RESIDENT_TASK_IDS,
                "fresh level<30 account must not be seeded with resident tasks",
            )
        return rows

    def test_natural_twelve_clears_flower_scores_notices_point_and_cold_receipts(self):
        initial_wallet = self._wallet()
        initial_values = self._role_values()
        initial_own = deepcopy(initial_values[14009])
        actual_hero_ids = {
            row["hero_base_info"]["id"]
            for row in initial_own["hero_info_list"]
            if type(row) is dict and type(row.get("hero_base_info")) is dict
        }
        trial_id = data.TRIAL_DATA["standard"][str(engine.HERO_REF_ID)]["id"]
        self.assertNotIn(trial_id, actual_hero_ids)
        activities = initial_values.get(11001, {"activity_list": []})
        self.assertFalse(ash_tasks.limited_context(activities, self.fx.plan._now()))
        initial_task_rows = self._task_snapshots()
        baseline_limited = set(initial_task_rows["role"] or {}) & ash_tasks.LIMITED_TASK_IDS
        baseline_resident = set(initial_task_rows["role"] or {}) & ash_tasks.RESIDENT_TASK_IDS

        for position, logical_id in enumerate(NORMAL_STAGE_ORDER):
            session, _frames = self._enter(logical_id)
            key, peer = self._udp_ready(session)
            report = self._udp_report(
                session, key=key, peer=peer, outcome=1,
                dead_count=1, enemy_dead_num=1,
            )
            self.assertEqual(report.outcome, 1)
            response, frames, _request = self._settle(session)
            self.assertEqual(response["result"], 0)
            result = self._notification(
                frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
            )["battle_result"]
            self.assertEqual(result["result"], 1)
            configured_film = data.CONTRACT["stages"][str(logical_id)]["film"]
            self.assertEqual(result["hero_id_list"], [engine.HERO_REF_ID])
            self.assertEqual(result["all_drop_list"], [{
                "battle_times": 1,
                "gain_list": [{"id": 79, "num": configured_film}],
            }])
            state = self._ash_state()
            self.assertIn(str(logical_id), state["stages"])
            self.assertEqual(state["stages"][str(logical_id)], {"point": 0})
            self.assertEqual(state["recent_report"]["first_reward_status"], "granted")
            expected_film = sum(
                data.CONTRACT["stages"][str(stage_id)]["film"]
                for stage_id in NORMAL_STAGE_ORDER[:position + 1]
            )
            self.assertEqual(self._wallet().get(79, 0),
                             initial_wallet.get(79, 0) + expected_film)
            notice = self._notification(
                frames, 68183, self.fx.plan._codec, "p68_pb.sc_68183",
            )
            self.assertEqual(
                notice["pass_stage"], {"stage_id": logical_id, "point": 0},
            )
            self._assert_shared_task_owner(baseline_limited, baseline_resident)

            if position == 3:
                self.assertEqual(expected_film, 30)
                before = self._snapshot()
                refused, _frames, _request = self._notice(92910301)
                self.assertEqual(refused["result"], 2)
                self.assertEqual(self._snapshot(), before)
                read, read_frames, _request = self._notice(92910201)
                self.assertEqual(read["result"], 0)
                self.assertEqual([row.command for row in read_frames], [12121])
                after_read = self._snapshot()
                self.assertEqual(
                    after_read["settings_revision"], before["settings_revision"] + 1,
                )
                repeated, _frames, _request = self._notice(92910201)
                self.assertEqual(repeated["result"], 0)
                self.assertEqual(self._snapshot(), after_read)

            if position == 6:
                self.assertEqual(expected_film, 50)
                before = self._snapshot()
                refused, _frames, _request = self._notice(92910301)
                self.assertEqual(refused["result"], 2)
                self.assertEqual(self._snapshot(), before)

            if position == 7:
                self.assertEqual(expected_film, 60)
                read, read_frames, _request = self._notice(92910301)
                self.assertEqual(read["result"], 0)
                self.assertEqual([row.command for row in read_frames], [12121])
                after_read = self._snapshot()
                repeated, _frames, _request = self._notice(92910301)
                self.assertEqual(repeated["result"], 0)
                self.assertEqual(self._snapshot(), after_read)

        state = self._ash_state()
        self.assertEqual(set(state["stages"]), {str(item) for item in NORMAL_STAGE_ORDER})
        self.assertEqual(state["notices"], [92910201, 92910301])
        self.assertEqual(len(self._ash_receipts()), 12)
        save_id = state["save_id"]
        expected_receipt_keys = sorted(
            canonical(["ash-first-v1", save_id, logical_id]).decode("ascii")
            for logical_id in NORMAL_STAGE_ORDER
        )
        self.assertEqual([row[0] for row in self._ash_receipts()], expected_receipt_keys)
        self.assertTrue(all(row[1] == "ash_first" for row in self._ash_receipts()))
        receipt_results = [json.loads(row[5]) for row in self._ash_receipts()]
        self.assertEqual(receipt_results, [
            {"items": [{
                "id": 79,
                "num": data.CONTRACT["stages"][str(logical_id)]["film"],
            }]}
            for logical_id in NORMAL_STAGE_ORDER
        ])
        self.assertEqual(self._wallet().get(79, 0), initial_wallet.get(79, 0) + 100)

        flower_id = engine.FLOWER_STAGE_ID
        for outcome, kills, expected_point in (
            (1, 20, 2000),
            (1, 40, 4000),
            (1, 10, 4000),
            (3, 5, 4000),
        ):
            session, _frames = self._enter(flower_id)
            key, peer = self._udp_ready(session)
            report = self._udp_report(
                session, key=key, peer=peer, outcome=outcome,
                dead_count=kills, enemy_dead_num=kills,
            )
            self.assertEqual(report.enemy_dead_num, kills)
            response, frames, _request = self._settle(session)
            self.assertEqual(response["result"], 0)
            battle_result = self._notification(
                frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
            )["battle_result"]
            self.assertEqual(battle_result["result"], outcome)
            self.assertEqual(battle_result["hero_id_list"], [engine.HERO_REF_ID])
            self.assertEqual(battle_result.get("all_drop_list", []), [])
            point_update = self._notification(
                frames, 68183, self.fx.plan._codec, "p68_pb.sc_68183",
            )
            self.assertEqual(
                point_update["pass_stage"],
                {"stage_id": flower_id, "point": kills * 100},
            )
            flower = self._ash_state()["stages"][str(flower_id)]
            self.assertEqual(flower["point"], expected_point)
            self.assertEqual(self._wallet().get(79, 0), initial_wallet.get(79, 0) + 100)
            self.assertEqual(len(self._ash_receipts()), 12)

        final_values = self._role_values()
        self.assertEqual(final_values[14009], initial_own)
        final_hero_ids = {
            row["hero_base_info"]["id"]
            for row in final_values[14009]["hero_info_list"]
            if type(row) is dict and type(row.get("hero_base_info")) is dict
        }
        self.assertNotIn(trial_id, final_hero_ids)
        final_wallet = self._wallet()
        self.assertEqual(final_wallet.get(40102, 0), initial_wallet.get(40102, 0))
        self.assertEqual(final_wallet.get(4, 0), initial_wallet.get(4, 0))

        point_provider = final_values[60201]
        self.assertEqual(point_provider["activity_id"], engine.ACTIVITY_ID)
        self.assertEqual(point_provider["point"], 100)
        previous_reward_list = deepcopy(point_provider.get("reward_list", []))
        available_rewards = [
            ident for ident in point_rules.REWARD_IDS
            if ident not in previous_reward_list
        ]
        self.assertTrue(available_rewards)
        reward_id = available_rewards[0]
        self.assertLessEqual(point_rules.REWARD_ROWS[reward_id]["need"], 100)
        before_claim_wallet = self._wallet()
        claimed, _frames, _request = self._call(60054, {
            "point_reward_id_list": [reward_id],
        })
        self.assertEqual(claimed["result"], 0)
        expected_items = [
            {"id": item_id, "num": amount}
            for item_id, amount in point_rules.REWARD_ROWS[reward_id]["reward_item_list"]
        ]
        self.assertEqual(claimed["reward_list"], expected_items)
        after_claim_values = self._role_values()
        expected_point_provider = deepcopy(point_provider)
        expected_point_provider["reward_list"] = [*previous_reward_list, reward_id]
        self.assertEqual(after_claim_values[60201], expected_point_provider)
        after_claim_wallet = self._wallet()
        self.assertEqual(after_claim_wallet.get(79, 0), before_claim_wallet.get(79, 0))
        self.assertEqual(after_claim_wallet.get(40102, 0), before_claim_wallet.get(40102, 0))
        self.assertEqual(after_claim_wallet.get(4, 0), before_claim_wallet.get(4, 0))
        for item_id in (1, 2, 40103):
            expected_delta = sum(
                amount for reward_item, amount in point_rules.REWARD_ROWS[reward_id]["reward_item_list"]
                if reward_item == item_id
            )
            self.assertEqual(
                after_claim_wallet.get(item_id, 0) - before_claim_wallet.get(item_id, 0),
                expected_delta,
            )

        before_cold = self._snapshot()
        self._cold()
        self.assertEqual(self._snapshot(), before_cold)
        cold_notices = self._notification(
            self.fx.init_frames, 12119, self.fx.plan._codec, "p12_pb.sc_12119",
        )["momotalk_list"]
        self.assertTrue({92910201, 92910301} <= set(cold_notices))

        # SQL-indexed first-clear receipts survive a cold reconstruction: a
        # repeat clear sends no 68183 and mints no second film reward.
        duplicate_session, _frames = self._enter(NORMAL_STAGE_ORDER[0])
        duplicate_key, duplicate_peer = self._udp_ready(duplicate_session)
        self._udp_report(
            duplicate_session, key=duplicate_key, peer=duplicate_peer,
            outcome=1, dead_count=1, enemy_dead_num=1,
        )
        repeated_clear, repeated_clear_frames, _request = self._settle(duplicate_session)
        self.assertEqual(repeated_clear["result"], 0)
        self.assertNotIn(68183, [row.command for row in repeated_clear_frames])
        repeated_battle_result = self._notification(
            repeated_clear_frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        self.assertEqual(repeated_battle_result["hero_id_list"], [engine.HERO_REF_ID])
        self.assertEqual(repeated_battle_result.get("all_drop_list", []), [])
        self.assertEqual(self._ash_state()["recent_report"]["first_reward_status"], "indexed")
        self.assertEqual(self._wallet().get(79, 0), initial_wallet.get(79, 0) + 100)
        self.assertEqual(len(self._ash_receipts()), 12)
        after_repeated_clear = self._snapshot()

        duplicate, _frames, _request = self._call(60054, {
            "point_reward_id_list": [reward_id],
        })
        self.assertEqual(duplicate["result"], 2)
        self.assertEqual(self._snapshot(), after_repeated_clear)
        self.assertEqual(self._role_values()[60201], expected_point_provider)

    def test_rejections_owner_peer_stale_lease_and_cold_orphan_replacement_are_readonly(self):
        first = NORMAL_STAGE_ORDER[0]
        later = NORMAL_STAGE_ORDER[1]
        valid = self._common(first)
        cases = []

        illegal_prerequisite = self._common(later)
        cases.append(("locked prerequisite", illegal_prerequisite))

        foreign_type = deepcopy(valid)
        foreign_type["type"] = 78
        cases.append(("foreign battle type", foreign_type))

        foreign_activity = deepcopy(valid)
        foreign_activity["activity_id"] += 1
        cases.append(("foreign activity", foreign_activity))

        foreign_standard = deepcopy(valid)
        foreign_standard["hero_list"][0]["hero_id"] += 1
        cases.append(("foreign trial standard", foreign_standard))

        foreign_owner = deepcopy(valid)
        foreign_owner["hero_list"][0]["owner_id"] = self._player_id() + 1
        cases.append(("foreign trial owner", foreign_owner))

        unearned_skill = int(max(
            data.CONTRACT["skills"],
            key=lambda skill_id: data.CONTRACT["skills"][skill_id],
        ))
        unearned_opts = deepcopy(valid)
        unearned_opts["opts"] = [{"key": 1, "value": [unearned_skill]}]
        cases.append(("unearned configured skill", unearned_opts))

        for label, common in cases:
            with self.subTest(rejection=label):
                self._assert_entry_rejected_without_mutation(common)

        before_unknown_notice = self._snapshot()
        unknown, _frames, _request = self._notice(92919999)
        self.assertEqual(unknown["result"], 2)
        self.assertEqual(self._snapshot(), before_unknown_notice)

        # Move the authenticated request ACK behind a newer response, then try
        # the otherwise-valid entry with that stale ACK.
        stale_source = self.fx.game._highest_server_index
        probe_before = self._snapshot()
        probe, _frames, _probe_request = self._call(
            60054, {"point_reward_id_list": []}, server_index=stale_source,
        )
        self.assertEqual(probe["result"], 2)
        self.assertEqual(self._snapshot(), probe_before)
        stale_ack = stale_source - 1
        before_stale = self._snapshot()
        self.fx.index += 1
        stale_frame = ClientFrame(
            54030, self.fx.index, stale_ack,
            self.fx.plan._codec.encode("p54_pb.cs_54030", {
                "common_info": valid, "is_restarted_battle": 0,
            }),
            8,
        )
        with self.assertRaisesRegex(
                InitializationError, "invalid-server-acknowledgement"):
            self.fx.handle(stale_frame)
        self.assertEqual(self._snapshot(), before_stale)
        self.assertIsNone(self.fx.plan._battle_sessions.current())
        self._reconnect()

        session, _frames = self._enter(first)
        pending_before = self._ash_state()["pending"]
        before_bad_bid = self._snapshot()
        bad_bid, _frames, _request = self._call(
            54032, {"battle_id": session.battle_id + 1},
        )
        self.assertEqual(bad_bid["result"], 2)
        self.assertEqual(self._snapshot(), before_bad_bid)
        self.assertIs(self.fx.plan._battle_sessions.current(), session)

        other_game, _other_broker = self.fx.auth.authenticate(
            self.fx.plan, self.fx.session,
        )
        other_init = other_game.handle(ClientFrame(10200, 0, 0, b"", 8))
        other_game.responses_sent(other_init)
        other_request = ClientFrame(
            54032, 1, other_game._highest_server_index,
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

        key, peer = self._udp_ready(session)
        before_foreign_peer = self._snapshot()
        foreign_body = self._mode_report_body(session)
        with self.assertRaises(ValueError):
            self.endpoint._application(
                ("foreign-peer", session.battle_id),
                SimpleNamespace(ready=True),
                AppFrame(1, 132, foreign_body, rpc_id=2),
            )
        self.assertEqual(self._snapshot(), before_foreign_peer)
        self.assertIsNone(session.report)
        self.assertEqual(self._ash_state()["pending"], pending_before)

        old_session = session
        old_attempt = pending_before["attempt"]
        old_bid = pending_before["bid"]
        self._cold()
        self.assertIsNone(self.fx.plan._battle_sessions.current())
        self.assertEqual(self._ash_state()["pending"], pending_before)

        # A normal entry replaces the cold orphan with a fresh bid and attempt.
        replacement, _frames = self._enter(first)
        replacement_pending = self._ash_state()["pending"]
        self.assertEqual(replacement_pending["attempt"], old_attempt + 1)
        self.assertNotEqual(replacement_pending["bid"], old_bid)
        self.assertEqual(replacement_pending["bid"], replacement.battle_id)
        new_key, new_peer = self._udp_ready(replacement)
        stale_report = self._mode_report_body(
            replacement, outcome=1, battle_id=old_session.battle_id,
        )
        before_stale_report = self._snapshot()
        with self.assertRaises(ValueError):
            self.endpoint._application(
                new_key, new_peer, AppFrame(1, 132, stale_report, rpc_id=2),
            )
        self.assertEqual(self._snapshot(), before_stale_report)
        self.assertIsNone(replacement.report)

        # A failed normal attempt clears only the pending slot; it creates no
        # stage clear, film, first-clear receipt, or dialogue progress.
        self._udp_report(
            replacement, key=new_key, peer=new_peer, outcome=3,
            dead_count=2, enemy_dead_num=2,
        )
        before_loss_film = self._wallet().get(79, 0)
        loss, loss_frames, _request = self._settle(replacement)
        self.assertEqual(loss["result"], 0)
        loss_result = self._notification(
            loss_frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        self.assertEqual(loss_result["result"], 3)
        self.assertEqual(loss_result["hero_id_list"], [engine.HERO_REF_ID])
        self.assertEqual(loss_result.get("all_drop_list", []), [])
        after_loss = self._ash_state()
        self.assertNotIn(str(first), after_loss["stages"])
        self.assertIsNone(after_loss["pending"])
        self.assertEqual(after_loss["recent_report"]["first_reward_status"], "none")
        self.assertEqual(self._wallet().get(79, 0), before_loss_film)
        self.assertEqual(self._ash_receipts(), [])

    def test_entry_settlement_codec_frame_sql_faults_retry_and_bounded_cold_read(self):
        codec = self.fx.plan._codec
        original_encode = codec.encode
        original_frame = account.encode_server_frame

        def fail_entry_body(message, payload):
            if message == "p54_pb.sc_54003":
                raise CodecError("injected-ash-entry-body")
            return original_encode(message, payload)

        def fail_entry_frame(frame):
            if frame.command == 54007:
                raise FramingError("injected-ash-entry-frame")
            return original_frame(frame)

        entry_faults = (
            patch.object(codec, "encode", side_effect=fail_entry_body),
            patch.object(account, "encode_server_frame", side_effect=fail_entry_frame),
            patch.object(
                self.fx.plan._settings_store.backend,
                "commit",
                side_effect=StoreError("injected-ash-entry-sql"),
            ),
        )
        for index, failure in enumerate(entry_faults):
            with self.subTest(phase="entry", failure=index):
                before = self._snapshot()
                response = None
                raised = None
                try:
                    with failure:
                        try:
                            response, _frames, _request = self._call(
                                54030, {
                                    "common_info": self._common(NORMAL_STAGE_ORDER[0]),
                                    "is_restarted_battle": 0,
                                },
                            )
                        except (InitializationError, CodecError,
                                FramingError, StoreError) as error:
                            raised = error
                    if response is not None:
                        self.assertEqual(response["result"], 2)
                    else:
                        self.assertIsNotNone(raised)
                finally:
                    self.assertEqual(self._snapshot(), before)
                    self.assertIsNone(self.fx.plan._battle_sessions.current())
                    self._reconnect()

        original_encode = self.fx.plan._codec.encode

        def fail_settlement_body(message, payload):
            if message == "p54_pb.sc_54033":
                raise CodecError("injected-ash-settle-body")
            return original_encode(message, payload)

        def fail_settlement_frame(frame):
            if frame.command == 54033:
                raise FramingError("injected-ash-settle-frame")
            return original_frame(frame)

        settlement_faults = (
            patch.object(codec, "encode", side_effect=fail_settlement_body),
            patch.object(account, "encode_server_frame", side_effect=fail_settlement_frame),
            patch.object(
                self.fx.plan._settings_store.backend,
                "commit",
                side_effect=StoreError("injected-ash-settle-sql"),
            ),
        )
        for index, failure in enumerate(settlement_faults):
            with self.subTest(phase="settlement", failure=index):
                session, _frames = self._enter(NORMAL_STAGE_ORDER[0])
                key, peer = self._udp_ready(session)
                self._udp_report(session, key=key, peer=peer, outcome=1)
                before_settlement = self._snapshot()
                response = None
                raised = None
                try:
                    with failure:
                        try:
                            response, _frames, _request = self._settle(session)
                        except (InitializationError, CodecError,
                                FramingError, StoreError) as error:
                            raised = error
                    if response is not None:
                        self.assertEqual(response["result"], 2)
                    else:
                        self.assertIsNotNone(raised)
                    self.assertEqual(self._snapshot(), before_settlement)
                    self.assertFalse(session.settled)
                    self.assertIsNone(session.response)
                    self.assertIsNotNone(session.report)
                finally:
                    # Failed response construction closes this connection.
                    # The committed begin remains an orphan and the next
                    # authenticated entry replaces it with a fresh bid.
                    self._reconnect()

        session, _frames = self._enter(NORMAL_STAGE_ORDER[0])
        key, peer = self._udp_ready(session)
        self._udp_report(session, key=key, peer=peer, outcome=1)
        settled, frames, _request = self._settle(session)
        self.assertEqual(settled["result"], 0)
        self.assertTrue(session.settled)
        self.assertIsNotNone(session.response)
        settled_result = self._notification(
            frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        self.assertEqual(settled_result["hero_id_list"], [engine.HERO_REF_ID])
        self.assertEqual(settled_result["all_drop_list"], [{
            "battle_times": 1,
            "gain_list": [{
                "id": 79,
                "num": data.CONTRACT["stages"][str(NORMAL_STAGE_ORDER[0])]["film"],
            }],
        }])
        self.assertEqual(len(self._ash_receipts()), 1)
        self.assertEqual(len(self._ash_state()["stages"]), 1)

        committed = self._snapshot()
        cached, cached_frames, _request = self._settle(session)
        self.assertEqual(cached["result"], 0)
        self.assertEqual([row.command for row in cached_frames], [54033])
        cached_result = self._notification(
            cached_frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        self.assertEqual(cached_result, settled_result)
        self.assertEqual(self._snapshot(), committed)

        # Reconstruct the accepted transaction through finite head reads only;
        # never iterate committed HistoryView or fingerprint a materialized prefix.
        backend_type = type(self.fx.plan._settings_store.backend)
        original_read_history = backend_type.read_history
        history_reads = []

        def guarded_read_history(store, head, offset, limit):
            history_reads.append((head.stream, offset, limit, head.count))
            if limit != 1 or offset != head.count - 1:
                raise AssertionError(
                    "Ash cold replay read a materialized history prefix: "
                    f"stream={head.stream} offset={offset} limit={limit} count={head.count}"
                )
            return original_read_history(store, head, offset, limit)

        original_fingerprint = ReplayCheckpoint._fingerprint

        def guarded_fingerprint(value):
            caller = inspect.currentframe().f_back.f_code.co_name
            if caller == "restore" and isinstance(value, (list, HistoryView)):
                raise AssertionError(
                    "Ash cold replay fingerprinted a materialized history prefix",
                )
            return original_fingerprint(value)

        before_cold = self._snapshot()
        with (
            patch.object(backend_type, "read_history", new=guarded_read_history),
            patch.object(HistoryView, "__iter__", side_effect=AssertionError(
                "Ash cold replay iterated committed HistoryView",
            )),
            patch.object(ReplayCheckpoint, "_fingerprint",
                         staticmethod(guarded_fingerprint)),
        ):
            self.fx.cold()
        self._attach_battle_runtime()
        self.assertEqual(self._snapshot(), before_cold)
        metrics = self.fx.plan._settings_store.backend.metrics
        self.assertLessEqual(metrics["history_rows_read"], 3, msg=repr(history_reads))
        self.assertLessEqual(len(history_reads), 3)
        for stream, offset, limit, head_count in history_reads:
            self.assertIn(stream, ("login", "role"))
            self.assertEqual(limit, 1)
            self.assertEqual(offset, head_count - 1)
        self.assertEqual(metrics["records_written"], 0)
        self.assertIsNone(self.fx.plan._battle_sessions.current())

        stale_settle, _frames, _request = self._settle(session)
        self.assertEqual(stale_settle["result"], 2)
        self.assertEqual(self._snapshot(), before_cold)


if __name__ == "__main__":
    import unittest

    unittest.main()
