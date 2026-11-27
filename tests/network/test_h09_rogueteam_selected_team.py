from copy import deepcopy
import unittest

from v5_server.business import h09_rogueteam as rogue
from tests.network.test_h09_rogueteam_pool301 import _fresh_run


class RogueSelectedBattleTeamTests(unittest.TestCase):
    def setUp(self):
        self.state = rogue.select_battle_node(_fresh_run((1084, 1039, 1139)), 102)

    def enter(self, state, team, *, bid=10001):
        return rogue.prepare_battle(state, battle_type=78, destination=102,
            battle_times=1, bid=bid, attempt=state['next_attempt'], team=team)

    def test_loss_retry_and_selected_hp_preserve_unreported_bench(self):
        team = [dict(hero_id=1084, temp_id=0), dict(hero_id=1039, temp_id=0)]
        entered, identity = self.enter(self.state, team)
        report = {'characters': [dict(hero_id=1084, hp=25, max_hp=100),
                                 dict(hero_id=1039, hp=0, max_hp=100)]}
        after, evidence, frames = rogue.apply_battle_result(entered, identity, 2, report)
        self.assertEqual([row['hp_ratio'] for row in after['heroes']], [2500, 0, 10000])
        self.assertEqual(evidence['identity']['team'], team)
        self.assertFalse(evidence['victory'])
        self.assertIsNone(after['battle_victory'])
        self.assertEqual(frames[0][0], 88019)
        snapshot = deepcopy(after)
        with self.assertRaisesRegex(ValueError, 'team-invalid'):
            self.enter(after, [dict(hero_id=1039, temp_id=0)], bid=10002)
        self.assertEqual(after, snapshot)
        retry, attempt = self.enter(after, [dict(hero_id=1139, temp_id=0)], bid=10002)
        won, evidence, _ = rogue.apply_battle_result(retry, attempt, 1,
            {'characters': [dict(hero_id=1139, hp=75, max_hp=100)]})
        self.assertEqual([row['hp_ratio'] for row in won['heroes']], [2500, 0, 7500])
        self.assertTrue(evidence['victory'])
        with self.assertRaisesRegex(ValueError, 'attempt-mismatch'):
            rogue.apply_battle_result(retry, identity, 1, report)

    def test_exact_participant_report_and_attempt_identity_reject_forgery(self):
        entered, identity = self.enter(self.state, [dict(hero_id=1084, temp_id=0)])
        before = deepcopy(entered)
        for chars in ([dict(hero_id=1139, hp=99, max_hp=100)],
                      [dict(hero_id=1084, hp=99, max_hp=100), dict(hero_id=1139, hp=99, max_hp=100)]):
            with self.assertRaisesRegex(ValueError, 'report-invalid'):
                rogue.apply_battle_result(entered, identity, 1, {'characters': chars})
            self.assertEqual(entered, before)
        forged = deepcopy(identity)
        forged['team'][0]['hero_id'] = 1139
        with self.assertRaisesRegex(ValueError, 'attempt-mismatch'):
            rogue.apply_battle_result(entered, forged, 1, None)
        # Absent HP remains absent evidence and retains every existing ratio.
        result, evidence, _ = rogue.apply_battle_result(entered, identity, 3, None)
        self.assertEqual(result['heroes'], entered['heroes'])
        self.assertNotIn('has_hp_report', evidence)
        self.assertIsNone(result['battle_victory'])

    def test_duplicate_trial_spoof_and_invalid_team_fail_before_attempt_consumed(self):
        before = deepcopy(self.state)
        for team in ([], [dict(hero_id=1084, temp_id=3061049)],
                     [dict(hero_id=1084, temp_id=0)] * 2,
                     [dict(hero_id=1084, temp_id=False)],
                     [dict(hero_id=1084, temp_id=0, hp_ratio=10000)]):
            with self.assertRaisesRegex(ValueError, 'team-invalid'):
                self.enter(self.state, team)
            self.assertEqual(self.state, before)


if __name__ == '__main__':
    unittest.main()
