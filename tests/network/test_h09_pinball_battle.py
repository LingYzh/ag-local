"""Pinball Boss bridge guards, Codec body, and isolated lease flow."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from v5_server.business import h06_session
from v5_server.business import h09_pinball as engine
from v5_server.business import h09_pinball_adapter as adapter
from v5_server.business import h09_pinball_battle as battle
from v5_server.business import h09_pinball_projector as mode
from v5_server.business import h09_pinball_rules as pinball_rules
from v5_server.business.h08_battle_session import BattleSession, BattleSessionError
from v5_server.network.battle_report import ModeReport
from v5_server.network.codec import Codec


ROOT = Path(__file__).resolve().parents[2]
NOW = 1_800_000_000
PLAYER_ID = 1001


def boss_ready_state(save_id=None):
    state = engine.fresh_state(save_id=save_id or str(uuid4()), now=NOW, fresh=True)
    for offset, stage_id in enumerate((40601, 40602, 40603, 40604), start=1):
        intent = engine.prepare_intent(state, engine.ACTION_FINISH,
            {"stage_id": stage_id, "score": 0, "harm": 1000}, NOW + offset)
        state, _ = engine.apply_intent(state, intent)
    return state


def common_info(*, owner_id=0):
    return {
        "type": 603,
        "dest": 5300105,
        "activity_id": 3840801,
        "battle_times": 1,
        "index": 0,
        "battle_vs": 305,
        "cooperate_unique_skill_id": 0,
        "cooperate_unique_skill_level": 0,
        "opts": [],
        "hero_list": [{"hero_id": 235, "hero_type": 2, "owner_id": owner_id}],
        "mimir_info": [{"mimir_id": 0, "hero_id": 0}],
    }


class _Sessions:
    def __init__(self, connection):
        self.connection = connection
        self.session = None
        self.cancelled = []
        self.settled = []

    def issue(self, owner, player_id, *, stage_id, mode, selection_snapshot, wire_dest=None):
        self.session = BattleSession(
            battle_id=7001,
            player_id=player_id,
            owner=owner,
            started_at=0,
            stage_id=stage_id,
            mode=mode,
            battle_times=1,
            selection_snapshot=selection_snapshot,
            wire_dest=wire_dest,
        )
        return self.session

    def cancel(self, session):
        self.cancelled.append(session)

    def mark_settled(self, session, response):
        session.response = response
        session.settled = True
        self.settled.append((session, response))


class PinballBattleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(
            (ROOT / "v5_server/artifacts/app307-resource321-static/schema.json").read_bytes(),
            h06_session.SCHEMA_SHA256,
        )

    def setUp(self):
        self.state = boss_ready_state()
        self.values = {12009: {"user_level": 46}}

    def test_reserved_catches_both_the_mode_type_and_destination(self):
        self.assertEqual(battle.STAGES, frozenset({5300105}))
        self.assertTrue(battle.reserved({"type": 603}))
        self.assertTrue(battle.reserved({"dest": 5300105}))
        self.assertFalse(battle.reserved({"type": 52, "dest": 5300104}))
        self.assertFalse(battle.reserved(None))

    def test_builder_emits_codec_valid_fully_equipped_trial_hero(self):
        values_before = deepcopy(self.values)
        state_before = deepcopy(self.state)
        body = battle.build_player(self.values, self.state, common_info(owner_id=PLAYER_ID),
                                   PLAYER_ID, channel=12, server=34)
        encoded = self.codec.encode("p54_pb.sc_54003", body)
        decoded = self.codec.decode("p54_pb.sc_54003", encoded)
        info = decoded["player_info"]["player_battle_info"]
        self.assertEqual(decoded["player_info"]["player_id"], PLAYER_ID)
        self.assertEqual((info["channel"], info["server"], info["level"]), (12, 34, 46))
        self.assertEqual(len(info["hero_list"]), 1)
        hero = info["hero_list"][0]
        self.assertEqual((hero["hero_base_info"]["id"], hero["hero_type"]), (235, 2))
        self.assertEqual(len(hero["equip_list"]), 6)
        self.assertEqual((self.values, self.state), (values_before, state_before))

    def test_builder_rejects_any_entry_or_team_drift(self):
        mutations = (
            ("type", 52), ("dest", 5300104), ("activity_id", 0),
            ("battle_times", 2), ("index", 1), ("battle_vs", 0),
            ("cooperate_unique_skill_id", 1), ("cooperate_unique_skill_level", 2),
            ("opts", [1]),
        )
        for field, value in mutations:
            common = common_info()
            common[field] = value
            with self.subTest(field=field), self.assertRaises(BattleSessionError):
                battle.build_player(self.values, self.state, common, PLAYER_ID,
                                    channel=12, server=34)

        for key, value in (("hero_id", 1194), ("hero_type", 1), ("owner_id", PLAYER_ID + 1)):
            common = common_info()
            common["hero_list"][0][key] = value
            with self.subTest(key=key), self.assertRaises(BattleSessionError):
                battle.build_player(self.values, self.state, common, PLAYER_ID,
                                    channel=12, server=34)

        mixed_team = common_info()
        mixed_team["hero_list"].append({"hero_id": 235, "hero_type": 2, "owner_id": 0})
        with self.assertRaises(BattleSessionError):
            battle.build_player(self.values, self.state, mixed_team, PLAYER_ID,
                                channel=12, server=34)

        locked = engine.fresh_state(save_id=self.state["save_id"], now=NOW, fresh=True)
        with self.assertRaises(pinball_rules.PinballError):
            battle.build_player(self.values, locked, common_info(), PLAYER_ID,
                                channel=12, server=34)

    def _connection(self, state):
        context = {"version": 1, "save_id": state["save_id"], "legacy_task_progress": {}}
        settings = {"revision": 5, "role_transactions": []}
        plan = SimpleNamespace(
            _settings_store=SimpleNamespace(snapshot=lambda: deepcopy(settings)),
            _now=lambda: NOW + 10,
            _battle_udp_port=21000,
        )
        plan._sqlite_runtime = SimpleNamespace(
            store=SimpleNamespace(save_id=state["save_id"]),
        )
        broker_config = SimpleNamespace(user_id=PLAYER_ID, channel_id=12, server_id=34)
        connection = SimpleNamespace(
            _plan=plan,
            _base=SimpleNamespace(_broker=SimpleNamespace(_config=broker_config)),
        )
        projector = mode.Projector({mode.PROVIDER_COMMAND: engine.render(state)})
        observed = {"state": state, "values": {**self.values, -89: context},
                    "projector": projector}
        return connection, plan, context, settings, observed

    def test_entry_issues_bound_lease_and_sends_only_required_frames(self):
        connection, plan, context, _settings, observed = self._connection(self.state)
        sessions = _Sessions(connection)
        frame = SimpleNamespace(command=54030, index=17)
        captured = {}

        def batch(_connection, _frame, rows, **kwargs):
            captured["rows"] = rows
            captured["kwargs"] = kwargs
            return tuple(rows)

        with (patch.object(adapter, "available", return_value=True),
              patch.object(adapter, "context", return_value=context),
              patch.object(adapter, "observe", return_value=observed),
              patch("v5_server.business.h08_seizure_battle._batch", side_effect=batch)):
            response = battle.enter(connection, frame,
                {"common_info": common_info(), "is_restarted_battle": 0}, sessions)

        self.assertEqual([row[0] for row in response], [54031, 54003, 54007])
        self.assertEqual(captured["kwargs"], {})
        session = sessions.session
        self.assertEqual((session.mode, session.stage_id, session.hero_ids),
                         ("pinball", 5300105, (235,)))
        self.assertEqual(session.wire_dest, 5300105)
        selected = session.selection_snapshot
        self.assertEqual((selected["save_id"], selected["activity_id"], selected["stage_id"],
                          selected["bid"]), (context["save_id"], 3840801, 5300105, 7001))
        self.assertIs(selected["owner"], connection)
        self.assertEqual(selected["before_projector"], observed["projector"].__dict__)
        self.assertNotIn("role_transaction", captured["kwargs"])

    def test_restart_request_is_a_business_failure_before_lease_creation(self):
        connection, _plan, _context, _settings, _observed = self._connection(self.state)
        sessions = _Sessions(connection)
        failure = ("failure",)
        with (patch.object(adapter, "available", return_value=True),
              patch("v5_server.business.h08_seizure_battle._failure", return_value=failure) as reject):
            response = battle.enter(connection, SimpleNamespace(command=54030),
                {"common_info": common_info(), "is_restarted_battle": 1}, sessions)
        self.assertEqual(response, failure)
        reject.assert_called_once()
        self.assertIsNone(sessions.session)

    def test_win_settles_one_boss_intent_then_replays_only_cached_result(self):
        connection, plan, context, settings, observed = self._connection(self.state)
        sessions = _Sessions(connection)
        session = sessions.issue(connection, PLAYER_ID, stage_id=5300105,
                                 mode="pinball", selection_snapshot={}, wire_dest=5300105)
        session.hero_ids = (235,)
        session.report = ModeReport(7001, PLAYER_ID, 1, 4200, (1,), (1,), 0)
        session.selection_snapshot = {
            "owner": connection, "player_id": PLAYER_ID, "bid": 7001, "mode": "pinball",
            "save_id": context["save_id"], "activity_id": 3840801, "stage_id": 5300105,
            "before_projector": deepcopy(observed["projector"].__dict__),
        }
        frame = SimpleNamespace(command=54032, index=18)
        batch_calls = []

        def preview(_plan, _settings, now, action, body, *, observation):
            tx = mode.make_intent(observation["projector"], action, body, now,
                                  observation["values"])
            candidate, _balances, _sources = observation["projector"].preview(
                tx, {}, observation["values"], {}, {})
            return tx, candidate.private_response_dto(), [], observation["values"]

        def batch(_connection, _frame, rows, **kwargs):
            batch_calls.append((deepcopy(rows), kwargs))
            return tuple(rows)

        observe = Mock(return_value=observed)
        with (patch.object(adapter, "available", return_value=True),
              patch.object(adapter, "context", return_value=context),
              patch.object(adapter, "observe", observe),
              patch.object(adapter, "preview", side_effect=preview),
              patch("v5_server.business.h08_seizure_battle._batch", side_effect=batch)):
            first = battle.settle(connection, frame, session, sessions)
            self.assertTrue(session.settled)
            self.assertEqual(first[-1][0], 54033)
            self.assertEqual(batch_calls[0][1]["revision"], settings["revision"])
            tx = batch_calls[0][1]["transaction"]
            self.assertEqual(tx["request"]["intent"]["action"], engine.ACTION_BOSS_FINISH)
            self.assertEqual(tx["request"]["intent"]["body"], {
                "stage_id": 40605, "barrier_id": 5300105,
                "from_battle": True, "score": 0, "harm": 0, "win": True,
            })
            self.assertEqual(first[-1][2]["battle_result"]["hero_id_list"], [235])
            self.assertEqual(first[-1][2]["battle_result"]["use_seconds"], 4)
            self.assertEqual(first[-1][2]["battle_result"]["all_drop_list"],
                             [{"battle_times": 1, "gain_list": [], "extra_list": []}])
            self.assertEqual(first[-1][2]["battle_result"]["star_list"], [])

            live = deepcopy(observed["projector"])
            live.__dict__.update(deepcopy(session.selection_snapshot["settled_projector"]))
            observe.return_value = {**observed, "projector": live}
            second = battle.settle(connection, frame, session, sessions)

        self.assertEqual(len(batch_calls), 2)
        self.assertEqual(len(batch_calls[1][0]), 1)
        self.assertEqual(batch_calls[1][0][0][0], 54033)
        self.assertNotIn("transaction", batch_calls[1][1])
        self.assertEqual(second, (batch_calls[1][0][0],))
        self.assertEqual(len(sessions.settled), 1)

    def test_loss_settles_with_no_projector_preview_or_role_transaction(self):
        connection, _plan, context, _settings, observed = self._connection(self.state)
        sessions = _Sessions(connection)
        session = sessions.issue(connection, PLAYER_ID, stage_id=5300105,
                                 mode="pinball", selection_snapshot={}, wire_dest=5300105)
        session.hero_ids = (235,)
        session.report = ModeReport(7001, PLAYER_ID, 3, 1800, (1,), (1,), 0)
        session.selection_snapshot = {
            "owner": connection, "player_id": PLAYER_ID, "bid": 7001, "mode": "pinball",
            "save_id": context["save_id"], "activity_id": 3840801, "stage_id": 5300105,
            "before_projector": deepcopy(observed["projector"].__dict__),
        }

        with (patch.object(adapter, "available", return_value=True),
              patch.object(adapter, "context", return_value=context),
              patch.object(adapter, "observe", return_value=observed),
              patch.object(adapter, "preview") as preview,
              patch("v5_server.business.h08_seizure_battle._batch",
                    side_effect=lambda _c, _f, rows, **_kw: tuple(rows)) as batch):
            response = battle.settle(connection, SimpleNamespace(command=54032), session, sessions)

        preview.assert_not_called()
        batch.assert_called_once()
        self.assertNotIn("transaction", batch.call_args.kwargs)
        self.assertEqual(response[-1][2]["battle_result"]["result"], 3)
        self.assertEqual(response[-1][2]["battle_result"]["clear_times"], 0)
        self.assertTrue(session.settled)

    def test_stale_selection_maps_to_settlement_failure_without_preview(self):
        connection, _plan, context, _settings, observed = self._connection(self.state)
        sessions = _Sessions(connection)
        session = sessions.issue(connection, PLAYER_ID, stage_id=5300105,
                                 mode="pinball", selection_snapshot={}, wire_dest=5300105)
        session.hero_ids = (235,)
        session.report = ModeReport(7001, PLAYER_ID, 1, 1800, (1,), (1,), 0)
        session.selection_snapshot = {
            "owner": connection, "player_id": PLAYER_ID, "bid": 7001, "mode": "pinball",
            "save_id": context["save_id"], "activity_id": 3840801, "stage_id": 5300105,
            "before_projector": deepcopy(observed["projector"].__dict__),
        }
        observed["projector"]._provider["hai_la_level"] += 1
        failure = ("failure",)

        with (patch.object(adapter, "available", return_value=True),
              patch.object(adapter, "context", return_value=context),
              patch.object(adapter, "observe", return_value=observed),
              patch.object(adapter, "preview") as preview,
              patch("v5_server.business.h08_seizure_battle._failure", return_value=failure) as reject):
            response = battle.settle(connection, SimpleNamespace(command=54032), session, sessions)

        self.assertEqual(response, failure)
        reject.assert_called_once()
        preview.assert_not_called()
        self.assertFalse(session.settled)


if __name__ == "__main__":
    unittest.main()
