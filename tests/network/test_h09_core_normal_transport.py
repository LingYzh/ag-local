"""Focused ordinary Core protocol and BattleSession transport checks."""
from copy import deepcopy
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
from unittest import TestCase

from v5_server.business import h09_core_normal as engine
from v5_server.business import h09_core_normal_battle as battle
from v5_server.business import h09_core_verification_data as catalog
from v5_server.business.h08_battle_session import BattleSessionError, BattleSessions
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.battle_report import ModeReport
from v5_server.network.codec import Codec


SAVE_ID = "123e4567-e89b-42d3-a456-426614174000"
NOW = int(datetime(2026, 11, 18, 22, 0, tzinfo=timezone.utc).timestamp())
PLAYER_ID = 1234567
SCHEMA_PATH = (
    Path(__file__).resolve().parents[2]
    / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
)


def _info_for_now():
    state = engine.initial_state(SAVE_ID, NOW)
    cycle = engine.render(state)["now_cycle"]
    return next(
        catalog.get_normal_info(ident)
        for ident in sorted(catalog.NORMAL_INFO_IDS)
        if (catalog.get_normal_info(ident)["cycle"] == cycle
            and catalog.get_normal_info(ident)["boss_type"] == 2
            and catalog.get_normal_info(ident)["difficult"] == 1)
    )


def _context():
    return {
        "version": 1,
        "save_id": SAVE_ID,
        "now": NOW,
        "user_level": 100,
        "owned_hero_ids": [1001],
    }


class CoreNormalTransportTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_type67_routes_core_without_reserving_ids_for_other_modes(self):
        info = _info_for_now()
        self.assertTrue(battle.reserved({"type": 67, "dest": 1}))
        self.assertFalse(battle.reserved({"type": 1, "dest": info["id"]}))
        self.assertFalse(battle.reserved({"type": 1, "dest": 0xFFFFFFFF}))
        self.assertFalse(battle.reserved(None))

    def test_battle_session_keeps_native_info_destination_and_real_stage(self):
        owner = object()
        info = _info_for_now()
        battle_ids = count(5001)
        sessions = BattleSessions(
            lambda candidate: candidate is owner,
            clock=lambda: 0,
            id_factory=lambda: next(battle_ids),
        )
        session = sessions.issue(
            owner, PLAYER_ID, stage_id=info["stage_id"], mode="core_normal",
            selection_snapshot={}, wire_dest=info["id"],
        )
        self.assertEqual(session.mode, "core_normal")
        self.assertEqual(session.stage_id, info["stage_id"])
        self.assertEqual(session.wire_dest, info["id"])
        retry = sessions.issue(
            owner, PLAYER_ID, stage_id=info["stage_id"], mode="core_normal",
            selection_snapshot={}, wire_dest=info["id"],
        )
        self.assertNotEqual(retry.battle_id, session.battle_id)
        self.assertIs(sessions.current(), retry)

    def test_cached_result_survives_claim_but_reset_and_rollover_revoke_it(self):
        owner = object()
        info = _info_for_now()
        initial = engine.initial_state(SAVE_ID, NOW)
        battle_id = 5002
        body = {"battle_id": battle_id, "info_id": info["id"], "hero_ids": [1001]}
        begun, _effect = engine.apply(initial, "begin", body, _context())
        identity = deepcopy(begun["pending"])

        sessions = BattleSessions(
            lambda candidate: candidate is owner,
            clock=lambda: 0,
            id_factory=lambda: battle_id,
        )
        session = sessions.issue(
            owner, PLAYER_ID, stage_id=info["stage_id"], mode="core_normal",
            selection_snapshot={}, wire_dest=info["id"],
        )
        session.hero_ids = (1001,)
        session.battle_times = 1
        session.selection_snapshot = {
            "owner": owner,
            "player_id": PLAYER_ID,
            "save_id": SAVE_ID,
            "period_start": begun["period_start"],
            "info_id": info["id"],
            "hero_ids": [1001],
            "pending": identity,
        }
        peer = object()
        self.assertTrue(sessions.ready(peer, PLAYER_ID, battle_id))
        report = ModeReport(battle_id, PLAYER_ID, engine.OUTCOME_WIN, 12_345, (1,), (1,))
        sessions.accept_report(peer, report)

        result_body = {
            "battle_id": battle_id,
            "outcome": report.outcome,
            "elapsed_ms": report.elapsed_ms,
        }
        settled, _effect = engine.apply(begun, "result", result_body, _context())
        result = battle._battle_result(session, report, NOW)
        response = ((54033, "p54_pb.sc_54033", {
            "result": 0, "battle_result": result,
        }),)
        sessions.mark_settled(session, response)
        self.assertEqual(
            battle._validate_lease(session, owner, PLAYER_ID, settled, SAVE_ID),
            identity,
        )

        claimed_state = deepcopy(settled)
        for row in claimed_state["records"]:
            row["cleared"] = True
            row["min_time_ms"] = 1000
        claimed_state = engine.validate_state(claimed_state)
        cycle = engine.render(claimed_state)["now_cycle"]
        reward_id = catalog.get_normal_rewards_for_cycle(cycle)[0]["id"]
        claimed_state, _effect = engine.apply(
            claimed_state, "claim", {"reward_ids": [reward_id]}, _context(),
        )
        self.assertEqual(
            battle._validate_lease(session, owner, PLAYER_ID, claimed_state, SAVE_ID),
            identity,
        )

        reset_state, _effect = engine.apply(
            claimed_state, "reset", {"type": 1}, _context(),
        )
        self.assertIsNone(reset_state["last_resolution"])
        with self.assertRaisesRegex(BattleSessionError, "cached-result-stale"):
            battle._validate_lease(session, owner, PLAYER_ID, reset_state, SAVE_ID)

        next_period = engine.initial_state(SAVE_ID, NOW + engine.PERIOD_SECONDS)
        with self.assertRaisesRegex(BattleSessionError, "selection-invalid"):
            battle._validate_lease(session, owner, PLAYER_ID, next_period, SAVE_ID)

    def test_sc75007_reward_list_is_nested_item_records(self):
        message = {
            "result": 0,
            "reward_list": [{"id": 51001, "num": 2}],
        }
        encoded = self.codec.encode("p75_pb.sc_75007", message)
        self.assertEqual(self.codec.decode("p75_pb.sc_75007", encoded), message)


if __name__ == "__main__":
    import unittest

    unittest.main()
