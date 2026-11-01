"""De-identified, fixed 18-row score fixture; no private captures at runtime."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from v5_server.business import h08_idol_score as score, h08_idol_pve as pve

GOLDEN = [(1,3,201,10,429,4,240,4,472),(2,3,201,10,429,5,264,28,496),
 (3,1,288,58,516,5,264,28,496),(4,3,201,10,429,1,220,9,457),
 (5,3,201,10,429,5,264,33,501),(6,1,288,58,516,4,264,28,496),
 (7,1,240,0,458,4,264,28,496),(8,3,201,0,419,3,220,4,452),
 (9,1,240,0,458,5,240,0,468)]


class ScoreGoldenTests(unittest.TestCase):
    def test_18_frozen_rows(self):
        for n, a, ap, ak, av, d, dp, dk, dv in GOLDEN:
            self.assertEqual(score.score_round([240,221,201,220,210],[pve.PLAYER_EFFECT],n,a),
                             {'peculiarity_score':ap,'skill_score':ak,'sum_score':av})
            self.assertEqual(score.score_round(pve.NPC_ATTRS,pve.NPC_EFFECTS,n,d),
                             {'peculiarity_score':dp,'skill_score':dk,'sum_score':dv})

    def test_local_rng_repeatable_and_weight_bounded(self):
        seed = bytes(range(32))
        self.assertEqual(score.styles(seed,[0,0,1,0,0],domain='attacker'),[3]*9)
        self.assertEqual(score.styles(seed,[26,17,23,17,17],domain='attacker'),
                         score.styles(seed,[26,17,23,17,17],domain='attacker'))
