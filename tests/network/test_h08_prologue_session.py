from __future__ import annotations

import unittest

from v5_server.business.h08_battle_session import (
    BattleSessionError,
    BattleSessions,
)
from v5_server.network.battle_report import BattleReport, PrologueReport


_PLAYER_ID = 22


class PrologueBattleSessionTests(unittest.TestCase):
    def setUp(self):
        self.owner = object()
        self.now = [100.0]
        self.next_id = [700]
        self.sessions = BattleSessions(
            lambda candidate: candidate is self.owner,
            clock=lambda: self.now[0],
            id_factory=self._issue_id,
        )

    def _issue_id(self):
        self.next_id[0] += 1
        return self.next_id[0]

    def _report(self, battle_id: int, *, elapsed_ms: int = 37_500,
                values: tuple[int, ...] = (2, 7)) -> PrologueReport:
        return PrologueReport(
            battle_id, _PLAYER_ID, 3, elapsed_ms, (27, 31), values,
        )

    def test_only_fixed_prologue_stages_are_eligible_for_prologue_mode(self):
        for stage_id in (*range(1_030_001, 1_030_008), 1_030_108):
            with self.subTest(stage_id=stage_id):
                session = self.sessions.issue(
                    self.owner, _PLAYER_ID, stage_id=stage_id, mode="prologue",
                )
                self.assertEqual(session.stage_id, stage_id)
                self.assertEqual(session.mode, "prologue")
                self.sessions.close()

        for stage_id in (1_030_000, 1_030_008, 3_070_120):
            with self.subTest(rejected_stage=stage_id):
                with self.assertRaisesRegex(BattleSessionError, "battle-stage-invalid"):
                    self.sessions.issue(
                        self.owner, _PLAYER_ID, stage_id=stage_id, mode="prologue",
                    )

        with self.assertRaisesRegex(BattleSessionError, "battle-stage-invalid"):
            self.sessions.issue(
                self.owner, _PLAYER_ID, stage_id="1030001", mode="prologue",
            )

    def test_prologue_ready_binds_peer_and_accepts_only_matching_prologue_reports(self):
        session = self.sessions.issue(
            self.owner, _PLAYER_ID, stage_id=1_030_001, mode="prologue",
        )
        peer = (("127.0.0.1", 20001), 55)
        other_peer = (("127.0.0.1", 20002), 66)

        with self.assertRaisesRegex(BattleSessionError, "battle-ready-mismatch"):
            self.sessions.ready(peer, _PLAYER_ID + 1, session.battle_id)
        with self.assertRaisesRegex(BattleSessionError, "battle-ready-mismatch"):
            self.sessions.ready(peer, _PLAYER_ID, session.battle_id + 1)
        self.assertTrue(self.sessions.ready(peer, _PLAYER_ID, session.battle_id))
        self.assertFalse(self.sessions.ready(peer, _PLAYER_ID, session.battle_id))
        with self.assertRaisesRegex(BattleSessionError, "battle-peer-mismatch"):
            self.sessions.ready(other_peer, _PLAYER_ID, session.battle_id)

        with self.assertRaisesRegex(BattleSessionError, "battle-result-mismatch"):
            self.sessions.accept_report(peer, BattleReport(
                session.battle_id, _PLAYER_ID, 1, 37_500, 1,
            ))
        with self.assertRaisesRegex(BattleSessionError, "battle-result-mismatch"):
            self.sessions.accept_report(peer, self._report(session.battle_id + 1))
        with self.assertRaisesRegex(BattleSessionError, "battle-result-mismatch"):
            self.sessions.accept_report(other_peer, self._report(session.battle_id))

        report = self._report(session.battle_id)
        self.assertIs(self.sessions.accept_report(peer, report), session)
        self.assertIs(session.report, report)
        self.assertIs(self.sessions.accept_report(peer, report), session)
        with self.assertRaisesRegex(BattleSessionError, "battle-result-conflict"):
            self.sessions.accept_report(peer, self._report(
                session.battle_id, values=(3, 7),
            ))
        self.sessions.mark_settled(session, ("settled",))
        self.assertTrue(session.settled)

    def test_prologue_elapsed_time_is_capped_and_report_is_required_to_settle(self):
        session = self.sessions.issue(
            self.owner, _PLAYER_ID, stage_id=1_030_002, mode="prologue",
        )
        peer = (("127.0.0.1", 20003), 77)
        self.sessions.ready(peer, _PLAYER_ID, session.battle_id)
        with self.assertRaisesRegex(BattleSessionError, "battle-result-range"):
            self.sessions.accept_report(peer, self._report(
                session.battle_id, elapsed_ms=600_001,
            ))
        with self.assertRaisesRegex(BattleSessionError, "battle-settlement-order"):
            self.sessions.mark_settled(session, ("must-not-settle",))

        self.now[0] += 601
        self.assertIsNone(self.sessions.current())
        with self.assertRaisesRegex(BattleSessionError, "battle-result-mismatch"):
            self.sessions.accept_report(peer, self._report(session.battle_id))

    def test_story_sessions_stay_off_udp_and_seizure_reports_stay_mode_bound(self):
        story = self.sessions.issue(
            self.owner, _PLAYER_ID, stage_id=1_030_001, mode="story",
        )
        with self.assertRaisesRegex(BattleSessionError, "battle-ready-mismatch"):
            self.sessions.ready((("127.0.0.1", 20004), 88),
                                _PLAYER_ID, story.battle_id)
        self.sessions.close()

        seizure = self.sessions.issue(
            self.owner, _PLAYER_ID, stage_id=3_070_120,
        )
        peer = (("127.0.0.1", 20005), 99)
        self.sessions.ready(peer, _PLAYER_ID, seizure.battle_id)
        with self.assertRaisesRegex(BattleSessionError, "battle-result-mismatch"):
            self.sessions.accept_report(peer, self._report(seizure.battle_id))


if __name__ == "__main__":
    unittest.main()
