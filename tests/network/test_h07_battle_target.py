from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from v5_server.business import h07_battle_target as target


class BattleTargetTests(unittest.TestCase):
    def test_selection_preserves_guarantees_and_other_state_and_replays(self):
        values = {43001: {"stage_base_id": 30004, "equip_suit_id": 22,
            "next_refresh_time": 100, "insure_list": [{"difficulty": 1, "insure_times": 2}]}}
        source = deepcopy(values)
        projector = target.Projector(values)
        ledger = [target.make_transaction(43004, {"equip_suit_id": suit}, 100 + i)
                  for i, suit in enumerate((80, 21, 22))]
        for tx in ledger:
            projector.apply(tx, {}, values, {}, {})
        self.assertEqual(projector.render_into({}), values)
        self.assertEqual(values, source)
        reopened = target.Projector(values)
        for tx in ledger:
            reopened.apply(tx, {}, values, {}, {})
        self.assertEqual(reopened.render_into({}), projector.render_into({}))

    def test_all_selectable_suits_and_invalid_ids(self):
        for suit in target.SUITS:
            self.assertIsNotNone(target.make_transaction(43004, {"equip_suit_id": suit}, 100))
        for suit in (True, 0, 1, 18, 20, 44, 83, -1, "80"):
            self.assertIsNone(target.make_transaction(43004, {"equip_suit_id": suit}, 100))
        self.assertIsNone(target.make_transaction(43004, {"equip_suit_id": 80, "other": 1}, 100))

    def test_reading_expired_clock_never_resets_guarantees_or_changes_seed(self):
        original = {"next_refresh_time": 100, "insure_list": [{"difficulty": 1, "insure_times": 5}]}
        for now in (99, 100, 86500, 900000):
            projected = target.current_provider(original, now)
            self.assertGreater(projected['next_refresh_time'], now)
            self.assertEqual((projected['next_refresh_time'] - 100) % 86400, 0)
            self.assertEqual(projected['insure_list'], original['insure_list'])
        self.assertEqual(original['next_refresh_time'], 100)


if __name__ == '__main__':
    unittest.main()
