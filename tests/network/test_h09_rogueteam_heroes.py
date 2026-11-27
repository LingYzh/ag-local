from copy import deepcopy
import json
import unittest

from v5_server.business import h09_rogueteam_heroes as heroes


class RogueHeroesTests(unittest.TestCase):
    def test_four_exact_trials_require_no_permanent_ownership_or_acquisition(self):
        for trial, hero in heroes.TRIAL_STANDARD_TO_HERO.items():
            source = [{'hero_id': hero, 'temp_id': trial, 'hp_ratio': 75}]
            before = deepcopy(source)
            roster = heroes.initial_roster(source, frozenset())
            self.assertEqual(roster, [{'hero_id': hero, 'temp_id': trial, 'hp_ratio': 10000}])
            self.assertEqual(heroes.battle_team(roster, [
                {'hero_id': trial, 'hero_type': 2}], frozenset(), 10001), roster)
            self.assertEqual(source, before)
            with self.assertRaisesRegex(ValueError, 'battle-team-invalid'):
                heroes.battle_team(roster, [{'hero_id': hero, 'hero_type': 1}], {hero}, 10001)

    def test_selected_team_is_distinct_from_roster_and_keeps_bench_hp(self):
        owned = {1084, 1039, 1139}
        roster = [
            {'hero_id': 1084, 'temp_id': 0, 'hp_ratio': 3000},
            {'hero_id': 1039, 'temp_id': 0, 'hp_ratio': 0},
            {'hero_id': 1139, 'temp_id': 0, 'hp_ratio': 5000},
            {'hero_id': 1049, 'temp_id': 3061049, 'hp_ratio': 7000},
        ]
        before = deepcopy(roster)
        selected = heroes.battle_team(roster, [
            {'hero_id': 3061049, 'hero_type': 2, 'owner_id': 10001},
            {'hero_id': 1084, 'hero_type': 1, 'owner_id': 0},
        ], owned, 10001)
        self.assertEqual([row['hero_id'] for row in selected], [1049, 1084])
        selected[0]['hp_ratio'] = 0
        self.assertEqual(roster, before)
        self.assertEqual(heroes.battle_team(json.loads(json.dumps(roster)), [
            {'hero_id': 1139, 'hero_type': 1}], owned, 10001), [roster[2]])

    def test_forged_trial_form_dead_bench_duplicate_owner_and_scalar_reject(self):
        roster = [{'hero_id': 1084, 'temp_id': 0, 'hp_ratio': 5000},
                  {'hero_id': 1039, 'temp_id': 0, 'hp_ratio': 0},
                  {'hero_id': 1049, 'temp_id': 3061049, 'hp_ratio': 10000}]
        before = deepcopy(roster)
        for refs in (
            [{'hero_id': 1039, 'hero_type': 1}],
            [{'hero_id': 1049, 'hero_type': 2}],
            [{'hero_id': 3061055, 'hero_type': 2}],
            [{'hero_id': 1084, 'hero_type': 1}, {'hero_id': 1084, 'hero_type': 1}],
            [{'hero_id': 1084, 'hero_type': 1, 'owner_id': 999}],
            [{'hero_id': 1084, 'hero_type': True}],
            [{'hero_id': True, 'hero_type': 1}],
            [{'hero_id': 1084, 'hero_type': 1, 'unexpected': 0}],
            [],
        ):
            with self.assertRaisesRegex(ValueError, 'battle-team-invalid'):
                heroes.battle_team(roster, refs, {1084, 1039}, 10001)
            self.assertEqual(roster, before)
        for bad in (
            [{'hero_id': 1084, 'temp_id': 0, 'hp_ratio': 10000}],
            [{'hero_id': 1039, 'temp_id': 3061049, 'hp_ratio': 10000}],
            [{'hero_id': 1049, 'temp_id': 3061049, 'hp_ratio': True}],
            [{'hero_id': 1049, 'temp_id': 3061049, 'hp_ratio': 10001}],
        ):
            with self.assertRaises(ValueError):
                heroes.initial_roster(bad, {1139})
        with self.assertRaises(ValueError):
            heroes.initial_roster([dict(hero_id=hero, temp_id=0, hp_ratio=10000)
                                   for hero in (1084, 1039, 1139, 1050)], {1084, 1039, 1139, 1050})


if __name__ == '__main__':
    unittest.main()
