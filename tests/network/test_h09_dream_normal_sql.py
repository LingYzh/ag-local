"""Ordinary Dream 3/4 natural RPC and type-10 battle through disposable SQLite.

Every battle result in this module is a synthetic opcode-132 PrologueReport
submitted through the real BattleEndpoint. This is SQL/RPC integration
evidence, not native-client gameplay evidence.
"""
from copy import deepcopy
from itertools import count
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h07_account_snapshot as account
from v5_server.business import h08_weekly_mode_rules as weekly
from v5_server.business import h09_dream_normal_data as data
from v5_server.business import h09_dream_normal_rules as normal_rules
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError, canonical
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_report import PrologueReport
from v5_server.network.battle_wire import AppFrame
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame, FramingError


class DreamNormalSqlTests(TestCase):
    def setUp(self):
        self.fx = _borrow_policy10_fixture(self)
        self._battle_ids = count(2**40)
        self._attach_battle_runtime()

    def _attach_battle_runtime(self):
        from v5_server.business.h08_battle_session import BattleSessions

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

    def _projector(self):
        return self.fx.plan._sqlite_runtime.role_state[
            "gear_projectors"
        ][weekly.PROVIDER_COMMAND]

    def _normal_state(self):
        state = getattr(self._projector(), "_dream_normal_state", None)
        self.assertIsInstance(state, dict, "normal Dream state must be naturally persisted")
        return deepcopy(normal_rules.validate(state))

    def _wallet(self):
        return deepcopy(self.fx._wallet_balances())

    def _claim_receipts(self):
        backend = self.fx.plan._settings_store.backend
        return backend._conn.execute(
            "SELECT receipt_key,family,input_sha256,source_seq,origin,result_payload "
            "FROM claim_receipts WHERE family='weekly_dream_normal_claim' "
            "ORDER BY receipt_key",
        ).fetchall()

    def _snapshot(self):
        state = getattr(self._projector(), "_dream_normal_state", None)
        return {
            "summary": self.fx.auth.summary(self.fx.plan),
            "state": None if state is None else deepcopy(normal_rules.validate(state)),
            "wallet": self._wallet(),
            "receipts": self._claim_receipts(),
        }

    def _persisted_snapshot(self):
        runtime = self.fx.plan._sqlite_runtime
        store = runtime.store
        return {
            "summary": self.fx.auth.summary(self.fx.plan),
            "commit_id": store.commit_id,
            "frontier": {name: head.count for name, head in store.heads.items()},
            "normal": self._normal_state(),
            "balances": deepcopy(runtime.role_state["balances"]),
            "sources": deepcopy(runtime.role_state["sources"]),
            "claim_receipts": self._claim_receipts(),
        }

    def _player_id(self):
        return self.fx.game._base._broker._config.user_id

    def _owned_heroes(self):
        settings = self.fx.plan._settings_store.snapshot()
        values = self.fx.plan._role_replay_values(settings, self.fx.plan._now())
        rows = values[14009]["hero_info_list"]
        ids = sorted({
            row["hero_base_info"]["id"] for row in rows
            if row.get("unlock") == 1
            and type(row.get("hero_base_info")) is dict
        })
        self.assertGreaterEqual(len(ids), 3, "fresh policy10 account must expose 3 owned heroes")
        return ids[:3]

    def _role_values(self):
        settings = self.fx.plan._settings_store.snapshot()
        now = self.fx.plan._now()
        values = self.fx.plan._role_replay_values(settings, now)
        _day, _days, balances, sources = self.fx.plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        own, _balances, _sources, _rewards = self.fx.plan._role_projection(
            now, settings, balances, sources,
        )
        values[14009] = own
        return values

    def _hero_base(self, hero_id):
        own = self._role_values()[14009]
        return deepcopy(next(
            row["hero_base_info"] for row in own["hero_info_list"]
            if row["hero_base_info"]["id"] == hero_id
        ))

    @staticmethod
    def _notification(frames, command, codec, message):
        row = next((item for item in frames if item.command == command), None)
        if row is None:
            raise AssertionError(f"missing notification {command}; got {[x.command for x in frames]}")
        return codec.decode(message, row.body)

    def _select(self, selected):
        response, frames, _request = self._call(45202, {"select": selected})
        self.assertEqual(response["result"], 0, f"menu selection {selected}")
        self.assertIn(45203, [row.command for row in frames])
        mode = self._notification(frames, 45201, self.fx.plan._codec, "p45_pb.sc_45201")
        self.assertEqual(mode["mode"], 1 if selected in (3, 4) else 2)
        if selected in (3, 4):
            provider = self._notification(frames, 45001, self.fx.plan._codec, "p45_pb.sc_45001")
            self.assertEqual(provider["area_id"], selected)
            self.assertEqual(len(provider["boss_challenge_list"]), 2 if selected == 3 else 3)
            return provider
        return None

    def _stage(self, group_id, ordinal=0):
        return data.get_group(group_id)["stages"][ordinal]

    def _common(self, stage_id, hero_ids, *, mode_type=10, activity_id=0):
        player_id = self._player_id()
        return {
            "type": mode_type,
            "dest": stage_id,
            "activity_id": activity_id,
            "battle_times": 1,
            "index": 0,
            "battle_vs": 305,
            "cooperate_unique_skill_id": 0,
            "cooperate_unique_skill_level": 1,
            "hero_list": [
                {"hero_id": hero_id, "hero_type": 1, "owner_id": player_id}
                for hero_id in hero_ids
            ],
            "mimir_info": [{"mimir_id": 0, "hero_id": 0}],
        }

    def _enter(self, stage_id, hero_ids, *, common=None):
        response, frames, request = self._call(54030, {
            "common_info": self._common(stage_id, hero_ids) if common is None else common,
            "is_restarted_battle": 0,
        })
        self.assertEqual(response["result"], 0)
        self.assertTrue({54031, 54003, 54007} <= {row.command for row in frames})
        session = self.fx.plan._battle_sessions.current()
        self.assertIsNotNone(session)
        self.assertEqual(session.mode, "dream_normal")
        self.assertEqual(session.stage_id, stage_id)
        self.assertEqual(session.hero_ids, tuple(hero_ids))
        start = self._notification(
            frames, 54007, self.fx.plan._codec, "p54_pb.sc_54007",
        )["battle_start"]
        self.assertEqual(start["result"], 0)
        self.assertEqual(int(start["battle_server_port"]), 32100)
        self.assertEqual(int(start["battle_id"]), session.battle_id)
        self.assertEqual(request.command, 54030)
        return session, frames

    @staticmethod
    def _varint(value):
        output = bytearray()
        while value >= 0x80:
            output.append((value & 0x7F) | 0x80)
            value >>= 7
        output.append(value)
        return bytes(output)

    @classmethod
    def _varint_field(cls, number, value):
        return cls._varint(number << 3) + cls._varint(value)

    @classmethod
    def _bytes_field(cls, number, value):
        return cls._varint((number << 3) | 2) + cls._varint(len(value)) + value

    @classmethod
    def _prologue_report_body(cls, session, *, outcome=1, elapsed_ms=120000,
                              dead_count=0, battle_id=None, player_id=None):
        stat_ids = (80, 88)
        stat_values = (1, 1)
        packed_ids = b"".join(cls._varint(value) for value in stat_ids)
        packed_values = b"".join(cls._varint(value) for value in stat_values)
        nested = cls._varint_field(2, elapsed_ms)
        nested += cls._varint_field(3, dead_count)
        nested += cls._bytes_field(14, packed_ids)
        nested += cls._bytes_field(15, packed_values)
        return (
            cls._varint_field(1, session.battle_id if battle_id is None else battle_id)
            + cls._varint_field(2, session.player_id if player_id is None else player_id)
            + cls._varint_field(3, outcome)
            + cls._bytes_field(4, nested)
        )

    def _udp_ready(self, session):
        key = ("dream-normal-synthetic-peer", session.battle_id)
        peer = SimpleNamespace(ready=False)
        body = (self._varint_field(1, session.player_id)
                + self._varint_field(2, session.battle_id))
        replies = self.endpoint._application(
            key, peer, AppFrame(1, 130, body, rpc_id=1),
        )
        self.assertTrue(any(row.opcode == 125 for row in replies))
        return key, peer

    def _udp_report(self, session, *, key, peer, outcome=1, elapsed_ms=120000,
                    dead_count=0, body=None):
        raw = (self._prologue_report_body(
            session, outcome=outcome, elapsed_ms=elapsed_ms,
            dead_count=dead_count,
        ) if body is None else body)
        replies = self.endpoint._application(
            key, peer, AppFrame(1, 132, raw, rpc_id=2),
        )
        self.assertTrue(any(row.opcode == 134 for row in replies))
        self.assertIs(type(session.report), PrologueReport)
        return session.report

    def _settle(self, session):
        response, frames, _request = self._call(
            54032, {"battle_id": session.battle_id},
        )
        return response, frames

    @staticmethod
    def _expected_rewards(area_id, star):
        entry = next(row for row in data.AREAS[area_id]["rewards"]
                     if row["star"] == star)
        return [{"id": drop[0], "num": drop[1]} for drop in entry["drops"]]

    def _claim(self, star):
        return self._call(45004, {"star": star})

    def _entry_rejected_without_mutation(self, common):
        before = self._snapshot()
        response, _frames, _request = self._call(54030, {
            "common_info": common,
            "is_restarted_battle": 0,
        })
        self.assertEqual(response["result"], 2)
        self.assertEqual(self._snapshot(), before)
        current = self.fx.plan._battle_sessions.current()
        self.assertTrue(current is None or current.settled)

    def test_natural_3_4_battle_team_claim_reset_cold_and_cross_area_state(self):
        initial_mode = self._notification(
            self.fx.init_frames, 45201, self.fx.plan._codec, "p45_pb.sc_45201",
        )
        self.assertEqual(initial_mode["mode"], 0)
        self.assertEqual(initial_mode["difficulty_list"], [3, 4, 101, 102])

        heroes = self._owned_heroes()
        self._entry_rejected_without_mutation(self._common(self._stage(5001), heroes))
        provider3 = self._select(3)
        state3 = self._normal_state()
        self.assertEqual(state3["area_id"], 3)
        self.assertEqual(len(state3["rosters"]["3"]), 2)
        self.assertEqual(len(state3["rosters"]["4"]), 3)
        group_a, group_b = state3["rosters"]["3"]
        self.assertEqual([row["group_id"] for row in provider3["boss_challenge_list"]],
                         state3["rosters"]["3"])
        stage_a = self._stage(group_a)

        # A valid 45110 save is durable and visible in the natural provider.
        saved, saved_frames, _request = self._call(45110, {
            "group_id": group_a,
            "heroes_cfg": heroes,
        })
        self.assertEqual(saved["result"], 0)
        self.assertEqual([row.command for row in saved_frames], [45111])
        saved_provider = normal_rules.provider(self._normal_state())
        saved_row = next(row for row in saved_provider["boss_challenge_list"]
                         if row["group_id"] == group_a)
        self.assertEqual(saved_row["last_heroes_cfg"], heroes)

        # Resource321 p14_pb.cs_14014 schema: field 1 is uint32 id, field 2
        # is repeated item_net_rec item_list. Spend only the account's existing 40102.
        exp_before = self._wallet().get(40102, 0)
        self.assertGreater(exp_before, 0)
        hero_before_training = self._hero_base(heroes[0])
        trained, training_frames, _request = self._call(14014, {
            "id": heroes[0],
            "item_list": [{"id": 40102, "num": 1}],
        })
        self.assertIn(14015, [row.command for row in training_frames])
        self.assertEqual(trained["result"], 0)
        hero_after_training = self._hero_base(heroes[0])
        self.assertNotEqual(hero_after_training, hero_before_training)
        self.assertEqual(self._wallet().get(40102, 0), exp_before - 1)
        with patch("random.Random", side_effect=AssertionError(
                "same-period cold Dream reconstruction sampled new rosters")):
            self._cold()
        self.assertEqual(self._hero_base(heroes[0]), hero_after_training)
        self.assertEqual(self._wallet().get(40102, 0), exp_before - 1)

        before_bad_team = self._snapshot()
        bad_team, _frames, _request = self._call(45110, {
            "group_id": group_a,
            "heroes_cfg": [0x7FFFFFFE, 0, 0],
        })
        self.assertEqual(bad_team["result"], 2)
        self.assertEqual(self._snapshot(), before_bad_team)

        # A legal static stage outside this week's selected roster is not a valid dest.
        foreign_group = next(gid for gid in data.AREAS[3]["boss_groups"]
                             if gid not in state3["rosters"]["3"])
        self._entry_rejected_without_mutation(
            self._common(self._stage(foreign_group), heroes),
        )
        self._entry_rejected_without_mutation(
            self._common(stage_a, heroes, activity_id=1),
        )
        self._entry_rejected_without_mutation(
            self._common(stage_a, heroes, mode_type=11),
        )
        self._entry_rejected_without_mutation(
            self._common(stage_a, [0x7FFFFFFE]),
        )

        # A reportless disconnect/quit never increments use_times or locks heroes.
        quit_session, quit_frames = self._enter(stage_a, heroes)
        player = self._notification(
            quit_frames, 54003, self.fx.plan._codec, "p54_pb.sc_54003",
        )
        battle_hero = next(
            row["hero_base_info"] for row in player["player_info"]["player_battle_info"]["hero_list"]
            if row["hero_base_info"]["id"] == heroes[0]
        )
        self.assertEqual(battle_hero["level"], hero_after_training["level"])
        self.assertEqual(battle_hero["exp"], hero_after_training["exp"])
        quit_before = self._normal_state()
        quit_reply, _frames = self._settle(quit_session)
        self.assertEqual(quit_reply["result"], 2)
        quit_after = self._normal_state()
        self.assertEqual(quit_after["use_times"], quit_before["use_times"])
        self.assertEqual(quit_after["groups"][str(group_a)]["used_heroes"], [])
        self.assertEqual(quit_after["groups"][str(group_a)]["finish_stage"], 0)
        self._reconnect()

        # Failure goes through UDP132/PrologueReport and also leaves counts and locks alone.
        failed_session, _frames = self._enter(stage_a, heroes)
        fail_key, fail_peer = self._udp_ready(failed_session)
        failed_report = self._udp_report(
            failed_session, key=fail_key, peer=fail_peer,
            outcome=3, elapsed_ms=120000, dead_count=2,
        )
        self.assertEqual(failed_report.outcome, 3)
        failed_before = self._normal_state()
        failed_reply, failed_frames = self._settle(failed_session)
        self.assertEqual(failed_reply["result"], 0)
        failed_result = self._notification(
            failed_frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        self.assertEqual(failed_result["result"], 3)
        self.assertEqual(failed_result["star_list"], [
            {"star_id": 1, "now_progress": 0, "need_progress": 1, "is_achieve": 0},
            {"star_id": 2, "now_progress": 0, "need_progress": 1, "is_achieve": 0},
            {"star_id": 3, "now_progress": 0, "need_progress": 1, "is_achieve": 0},
        ])
        failed_after = self._normal_state()
        self.assertEqual(failed_after["use_times"], failed_before["use_times"])
        self.assertEqual(failed_after["groups"][str(group_a)]["used_heroes"], [])
        self.assertEqual(failed_after["groups"][str(group_a)]["star_info"], [])

        # Insufficient stars cannot pay. This is a real RPC on the fresh state.
        before_insufficient = self._snapshot()
        insufficient, _frames, _request = self._claim(3)
        self.assertEqual(insufficient["result"], 2)
        self.assertEqual(self._snapshot(), before_insufficient)

        # A three-star synthetic win exercises actual entry, 132, 54032 and separate wire shapes.
        before_win = self._normal_state()
        win_session, entry_frames = self._enter(stage_a, heroes)
        self.assertIn(54031, [row.command for row in entry_frames])
        self.assertIn(54003, [row.command for row in entry_frames])
        self.assertIn(54007, [row.command for row in entry_frames])
        self.assertEqual(self._normal_state()["use_times"], before_win["use_times"])
        win_key, win_peer = self._udp_ready(win_session)
        win_report = self._udp_report(
            win_session, key=win_key, peer=win_peer,
            outcome=1, elapsed_ms=120000, dead_count=0,
        )
        self.assertEqual(win_report.outcome, 1)
        self.assertEqual(win_report.elapsed_ms, 120000)
        self.assertEqual(win_report.dead_count, 0)

        # Wrong TCP bid and wrong UDP peer are rejected without changing the attempt.
        before_wrong_bid = self._snapshot()
        wrong_bid, _frames, _request = self._call(
            54032, {"battle_id": win_session.battle_id + 1},
        )
        self.assertEqual(wrong_bid["result"], 2)
        self.assertEqual(self._snapshot(), before_wrong_bid)
        before_wrong_peer = self._snapshot()
        with self.assertRaises(ValueError):
            self.endpoint._application(
                ("foreign-dream-peer", win_session.battle_id),
                SimpleNamespace(ready=True),
                AppFrame(1, 132, self._prologue_report_body(win_session), rpc_id=3),
            )
        self.assertEqual(self._snapshot(), before_wrong_peer)

        win_reply, win_frames = self._settle(win_session)
        self.assertEqual(win_reply["result"], 0)
        win_result = self._notification(
            win_frames, 54033, self.fx.plan._codec, "p54_pb.sc_54033",
        )["battle_result"]
        expected_progress = [
            {"star_id": 1, "now_progress": 1, "need_progress": 1, "is_achieve": 1},
            {"star_id": 2, "now_progress": 1, "need_progress": 1, "is_achieve": 1},
            {"star_id": 3, "now_progress": 1, "need_progress": 1, "is_achieve": 1},
        ]
        self.assertEqual(win_result["star_list"], expected_progress)
        provider_after_win = self._notification(
            win_frames, 45001, self.fx.plan._codec, "p45_pb.sc_45001",
        )
        row_after_win = next(row for row in provider_after_win["boss_challenge_list"]
                             if row["group_id"] == group_a)
        self.assertEqual(row_after_win["finish_stage"], stage_a)
        self.assertEqual(row_after_win["used_heroes"], heroes)
        self.assertEqual(row_after_win["star_info"], [
            {"stage_id": stage_a, "star_list": [1, 1, 1]},
        ])
        self.assertNotEqual(row_after_win["star_info"], win_result["star_list"])
        self.assertEqual(provider_after_win["use_times"], 1)

        # Team and entry both reject heroes already locked by a different group.
        before_locked_team = self._snapshot()
        locked_team, _frames, _request = self._call(45110, {
            "group_id": group_b,
            "heroes_cfg": heroes,
        })
        self.assertEqual(locked_team["result"], 2)
        self.assertEqual(self._snapshot(), before_locked_team)
        self._entry_rejected_without_mutation(self._common(self._stage(group_b), heroes))

        # Reset is allowed before any period claim, clears only this group and never refunds use_times.
        before_reset = self._normal_state()
        reset, reset_frames, _request = self._call(45006, {"group_id": group_a})
        self.assertEqual(reset["result"], 0)
        reset_provider = self._notification(
            reset_frames, 45001, self.fx.plan._codec, "p45_pb.sc_45001",
        )
        reset_row = next(row for row in reset_provider["boss_challenge_list"]
                         if row["group_id"] == group_a)
        self.assertEqual(reset_provider["use_times"], before_reset["use_times"])
        self.assertEqual(reset_row.get("finish_stage", 0), 0)
        self.assertEqual(reset_row.get("used_heroes", []), [])
        self.assertEqual(reset_row.get("star_info", []), [])
        self.assertEqual(reset_row["last_heroes_cfg"], heroes)

        # Re-clear after reset, then collect exactly the configured area-3 items.
        claim_session, _frames = self._enter(stage_a, heroes)
        claim_key, claim_peer = self._udp_ready(claim_session)
        self._udp_report(claim_session, key=claim_key, peer=claim_peer)
        claim_battle, claim_frames = self._settle(claim_session)
        self.assertEqual(claim_battle["result"], 0)
        self.assertIn(45001, [row.command for row in claim_frames])
        self.assertEqual(self._normal_state()["use_times"], before_reset["use_times"] + 1)
        balance_before = self._wallet()
        reward_items = self._expected_rewards(3, 3)
        claimed, claim_frames, _request = self._claim(3)
        self.assertEqual(claimed["result"], 0)
        self.assertEqual(claimed["item_list"], reward_items)
        balance_after = self._wallet()
        for item in reward_items:
            self.assertEqual(balance_after.get(item["id"], 0) - balance_before.get(item["id"], 0),
                             item["num"])
        claimed_provider = self._notification(
            claim_frames, 45001, self.fx.plan._codec, "p45_pb.sc_45001",
        )
        self.assertEqual(claimed_provider["receive_star_list"], [3])

        period_id = self._normal_state()["period_id"]
        receipt_key = canonical([
            "weekly_dream_normal_claim", 3, period_id,
        ]).decode("ascii")
        receipt = self.fx.plan._settings_store.backend.receipt(receipt_key)
        self.assertIsNotNone(receipt)
        self.assertEqual(receipt["family"], "weekly_dream_normal_claim")
        self.assertEqual(receipt["result"], {"items": reward_items})
        self.assertEqual(len(self._claim_receipts()), 1)

        # A claimed period blocks both group reset and a duplicate claim.
        before_claim_guards = self._snapshot()
        blocked_reset, _frames, _request = self._call(45006, {"group_id": group_a})
        self.assertEqual(blocked_reset["result"], 2)
        duplicate, _frames, _request = self._claim(3)
        self.assertEqual(duplicate["result"], 2)
        self.assertEqual(self._snapshot(), before_claim_guards)

        # Area switches preserve both area rosters, progress, use_times and shared claim history.
        state_after_claim = self._normal_state()
        with patch("random.Random", side_effect=AssertionError(
                "same-period Dream switch sampled new rosters")):
            area4_provider = self._select(4)
        state4 = self._normal_state()
        self.assertEqual(state4["rosters"], state_after_claim["rosters"])
        self.assertEqual(state4["groups"], state_after_claim["groups"])
        self.assertEqual(state4["claimed"], [3])
        group4 = state4["rosters"]["4"][0]
        stage4 = self._stage(group4)
        area4_session, _frames = self._enter(stage4, heroes)
        area4_key, area4_peer = self._udp_ready(area4_session)
        self._udp_report(area4_session, key=area4_key, peer=area4_peer)
        area4_settle, _frames = self._settle(area4_session)
        self.assertEqual(area4_settle["result"], 0)
        self.assertEqual(self._normal_state()["use_times"], state4["use_times"] + 1)
        area4_before_duplicate = self._snapshot()
        duplicate_area4, _frames, _request = self._claim(3)
        self.assertEqual(duplicate_area4["result"], 2)
        self.assertEqual(self._snapshot(), area4_before_duplicate)
        self.assertEqual(area4_provider["area_id"], 4)

        # 3 -> 4 -> 101 -> 102 -> 3 does not reroll normal rosters or erase either area's state.
        before_modes = self._normal_state()
        self._select(101)
        self._select(102)
        with patch("random.Random", side_effect=AssertionError(
                "returning to Dream sampled new rosters")):
            self._select(3)
        after_modes = self._normal_state()
        expected_after_modes = deepcopy(before_modes)
        expected_after_modes["area_id"] = 3
        expected_after_modes["generation"] += 1
        self.assertEqual(after_modes, expected_after_modes)
        self.assertEqual(after_modes["rosters"], state_after_claim["rosters"])
        self.assertEqual(after_modes["claimed"], [3])
        self.assertEqual(self.fx.plan._settings_store.backend.receipt(receipt_key), receipt)

        # Cold SQL reconstruction keeps mode/state, balances and permanent receipt aligned.
        before_cold = self._snapshot()
        with patch("random.Random", side_effect=AssertionError(
                "same-period cold Dream reconstruction sampled new rosters")):
            self._cold()
        self.assertEqual(self._snapshot(), before_cold)
        cold_duplicate, _frames, _request = self._claim(3)
        self.assertEqual(cold_duplicate["result"], 2)
        self.assertEqual(self._snapshot(), before_cold)

    def test_daily_weekly_rollover_stale_report_and_clock_rollback(self):
        _, next_week = weekly.period_bounds('dream', self.fx.auth.NOW)
        self.fx.auth.NOW = next_week + 30
        self._select(3)
        heroes = self._owned_heroes()
        state = self._normal_state()
        group_id = state["rosters"]["3"][0]
        stage1 = self._stage(group_id, 0)
        session, _frames = self._enter(stage1, heroes)
        key, peer = self._udp_ready(session)
        self._udp_report(session, key=key, peer=peer)
        result, _frames = self._settle(session)
        self.assertEqual(result["result"], 0)
        claimed, _frames, _request = self._claim(3)
        self.assertEqual(claimed["result"], 0)
        self.assertEqual(self._normal_state()["claimed"], [3])
        original = self._normal_state()
        self.assertEqual(original["use_times"], 1)

        # Daily 05:00 refresh clears only challenge count.
        next_daily = original["daily_id"] + 86400
        self.assertLess(next_daily, original["period_id"] + normal_rules.WEEK_SECONDS)
        self.fx.auth.NOW = next_daily + 30
        self._select(3)
        daily = self._normal_state()
        self.assertEqual(daily["period_id"], original["period_id"])
        self.assertEqual(daily["daily_id"], next_daily)
        self.assertEqual(daily["use_times"], 0)
        self.assertEqual(daily["rosters"], original["rosters"])
        self.assertEqual(daily["groups"], original["groups"])
        self.assertEqual(daily["claimed"], [3])

        # Hold an actual old-period session and accepted UDP132 report across Thursday 05:00.
        stage2 = self._stage(group_id, 1)
        old_session, _frames = self._enter(stage2, heroes)
        old_key, old_peer = self._udp_ready(old_session)
        old_report = self._udp_report(old_session, key=old_key, peer=old_peer)
        self.assertEqual(old_report.outcome, 1)
        before_stale_settle = self._normal_state()
        self.assertEqual(before_stale_settle["period_id"], original["period_id"])
        next_period = original["period_id"] + normal_rules.WEEK_SECONDS
        self.fx.auth.NOW = next_period + 30
        wallet_before_stale = self._wallet()
        stale, stale_frames = self._settle(old_session)
        self.assertEqual(stale["result"], 2)
        self.assertEqual([row.command for row in stale_frames].count(54033), 1)
        self.assertNotIn(45001, [row.command for row in stale_frames])

        # The stale report earns nothing; the request path may persist the due period refresh.
        after_stale_settle = self._normal_state()
        self.assertEqual(after_stale_settle["period_id"], next_period)
        self.assertEqual(after_stale_settle["daily_id"], next_period)
        self.assertEqual(after_stale_settle["claimed"], [])
        self.assertEqual(after_stale_settle["use_times"], 0)
        self.assertTrue(all(row["finish_stage"] == 0
                            and row["used_heroes"] == []
                            and row["star_info"] == []
                            for row in after_stale_settle["groups"].values()))
        transactions = self.fx.plan._settings_store.snapshot()["role_transactions"]
        self.assertFalse(any(
            row["kind"] == "weekly_dream_normal_complete"
            and row["request"].get("battle_id") == old_session.battle_id
            for row in transactions
        ))
        wallet_after_stale = self._wallet()
        for item_id in (41, 37):
            self.assertEqual(wallet_after_stale.get(item_id, 0),
                             wallet_before_stale.get(item_id, 0))
        self.assertEqual(len(self._claim_receipts()), 1)
        new_period_receipt = canonical([
            "weekly_dream_normal_claim", 3, next_period,
        ]).decode("ascii")
        self.assertIsNone(self.fx.plan._settings_store.backend.receipt(new_period_receipt))

        # Cold login at the new period preserves the refreshed roster; progress and claim stay cleared.
        self._cold()
        fresh = self._normal_state()
        self.assertEqual(fresh["period_id"], next_period)
        self.assertEqual(fresh["daily_id"], next_period)
        self.assertEqual(fresh["area_id"], 3)
        self.assertEqual(fresh["claimed"], [])
        self.assertEqual(fresh["use_times"], 0)
        self.assertEqual(len(fresh["rosters"]["3"]), 2)
        self.assertEqual(len(fresh["rosters"]["4"]), 3)
        self.assertNotEqual(fresh["rosters"], original["rosters"])
        self.assertTrue(all(row["finish_stage"] == 0
                            and row["used_heroes"] == []
                            and row["star_info"] == []
                            for row in fresh["groups"].values()))
        old_receipt_key = canonical([
            "weekly_dream_normal_claim", 3, original["period_id"],
        ]).decode("ascii")
        self.assertIsNotNone(self.fx.plan._settings_store.backend.receipt(old_receipt_key))
        self.assertEqual(len(self._claim_receipts()), 1)

        # A clock rollback cannot lower the persisted daily/weekly watermarks or erase claim receipts.
        current = deepcopy(fresh)
        rollback_before = self._persisted_snapshot()
        old_clock = original["daily_id"] + 1
        self.fx.auth.NOW = old_clock
        with self.assertRaises(InitializationError) as rollback_error:
            rollback_select, _frames, _request = self._call(45202, {"select": 3})
        # ReplayCheckpoint refuses to project committed future history at a regressed clock.
        self.assertEqual(rollback_error.exception.code, "sqlite-checkpoint-future")
        rolled = self._normal_state()
        self.assertEqual(rolled["period_id"], current["period_id"])
        self.assertEqual(rolled["daily_id"], current["daily_id"])
        self.assertEqual(rolled["rosters"], current["rosters"])
        self.assertEqual(rolled["claimed"], current["claimed"])
        self.assertIsNotNone(self.fx.plan._settings_store.backend.receipt(old_receipt_key))
        self.assertEqual(len(self._claim_receipts()), 1)
        self.assertEqual(self._persisted_snapshot(), rollback_before)

    def test_entry_and_claim_body_frame_sql_failures_are_atomic_then_recover(self):
        self._select(3)
        heroes = self._owned_heroes()
        state = self._normal_state()
        group_id = state["rosters"]["3"][0]
        stage = self._stage(group_id)
        common = self._common(stage, heroes)
        original_encode = self.fx.plan._codec.encode
        original_frame = account.encode_server_frame

        def try_fault(call, failure):
            response = None
            raised = None
            with failure:
                try:
                    response = call()
                except (InitializationError, CodecError, FramingError, StoreError) as error:
                    raised = error
            if response is not None:
                self.assertEqual(response[0]["result"], 2)
            else:
                self.assertIsNotNone(raised)

        entry_faults = (
            patch.object(
                self.fx.plan._codec, "encode",
                side_effect=lambda message, payload: (
                    (_ for _ in ()).throw(CodecError("injected-dream-entry-body"))
                    if message == "p54_pb.sc_54003" else original_encode(message, payload)
                ),
            ),
            patch.object(
                account, "encode_server_frame",
                side_effect=lambda frame: (
                    (_ for _ in ()).throw(FramingError("injected-dream-entry-frame"))
                    if frame.command == 54007 else original_frame(frame)
                ),
            ),
            patch.object(
                self.fx.plan._settings_store.backend, "commit",
                side_effect=StoreError("injected-dream-entry-sql"),
            ),
        )
        for index, failure in enumerate(entry_faults):
            with self.subTest(phase="entry", fault=index):
                before = self._snapshot()
                try:
                    try_fault(lambda: self._call(54030, {
                        "common_info": common,
                        "is_restarted_battle": 0,
                    }), failure)
                finally:
                    self.assertEqual(self._snapshot(), before)
                    self.assertIsNone(self.fx.plan._battle_sessions.current())
                    self._reconnect()

        # A successful battle makes the 3-star claim eligible before claim fault injection.
        session, _frames = self._enter(stage, heroes)
        key, peer = self._udp_ready(session)
        self._udp_report(session, key=key, peer=peer)
        settled, _frames = self._settle(session)
        self.assertEqual(settled["result"], 0)
        self.assertEqual(self._normal_state()["groups"][str(group_id)]["star_info"], [
            {"stage_id": stage, "star_list": [1, 1, 1]},
        ])

        claim_faults = (
            patch.object(
                self.fx.plan._codec, "encode",
                side_effect=lambda message, payload: (
                    (_ for _ in ()).throw(CodecError("injected-dream-claim-body"))
                    if message == "p45_pb.sc_45005" else original_encode(message, payload)
                ),
            ),
            patch.object(
                account, "encode_server_frame",
                side_effect=lambda frame: (
                    (_ for _ in ()).throw(FramingError("injected-dream-claim-frame"))
                    if frame.command == 45005 else original_frame(frame)
                ),
            ),
            patch.object(
                self.fx.plan._settings_store.backend, "commit",
                side_effect=StoreError("injected-dream-claim-sql"),
            ),
        )
        for index, failure in enumerate(claim_faults):
            with self.subTest(phase="claim", fault=index):
                before = self._snapshot()
                try:
                    try_fault(lambda: self._claim(3), failure)
                finally:
                    self.assertEqual(self._snapshot(), before)
                    self._reconnect()

        recovered, _frames, _request = self._claim(3)
        self.assertEqual(recovered["result"], 0)
        self.assertEqual(recovered["item_list"], self._expected_rewards(3, 3))
        self.assertEqual(len(self._claim_receipts()), 1)


if __name__ == "__main__":
    import unittest

    unittest.main()
