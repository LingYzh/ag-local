from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_resource_battles as battle
from v5_server.business import h08_resource_battle_rules as rules
from v5_server.business import h07_task_rewards as tasks


def fixture():
    ids = set(rules.STAGES)
    for stage in rules.STAGES.values():
        ids.update(stage['pre_need_unlock_id_list'])
    values = {25009: {'daily_battle_list': [{'id': i, 'clear_times': 1} for i in sorted(ids)],
                      'extension': 'preserve'},
              15009: {'last_fatigue_recover_time': 10, 'currency_list': [{'id': 4, 'num': 1000}]},
              23009: {'total_exp': sum(tasks.USER_LEVEL_EXP)},
              42001: {'enchantment_battle_list': list(range(1,31))},
              17009: {'material_list': []}}
    return values, {'hero_info_list': []}, {4: 1000}, {4: 15009}


def transaction(stage=2010105, count=1, sweep=False):
    tx = battle.make_transaction(stage, 123, 20, battle_times=count, sweep=sweep)
    tx['request']['rng_seed'] = '1234567890abcdef1234567890abcdef'
    return tx


class ResourceBattlesTests(unittest.TestCase):
    def test_all_frozen_stages_can_enter(self):
        values, own, balances, sources = fixture()
        for ident in rules.STAGES:
            with self.subTest(stage=ident):
                self.assertTrue(battle.entry_allowed(values, ident))
                p = battle.Projector(values)
                p.apply(transaction(ident), deepcopy(own), values, dict(balances), dict(sources))
                self.assertEqual(len(p.response['drop_groups']), 1)

    def test_entire_config_families_and_current_rotation(self):
        self.assertEqual(sum(row['battle_type']==2 for row in rules.STAGES.values()),37)
        self.assertEqual(sum(row['battle_type']==8 for row in rules.STAGES.values()),90)
        values, *_ = fixture()
        values[42001]['enchantment_battle_list'] = [28,2,23]
        for group in (28,2,23):
            for difficulty in (1,2,3):
                self.assertTrue(battle.entry_allowed(values,2030000+group*10+difficulty))
        self.assertFalse(battle.entry_allowed(values,2030093))
        self.assertFalse(battle.entry_allowed(values,2030123,sweep=True))
        values[42001]['enchantment_battle_list'] = [2,2]
        self.assertFalse(battle.entry_allowed(values,2030023))

    def test_coin_distribution_membership_and_inventory(self):
        values, own, balances, sources = fixture()
        p = battle.Projector(values)
        gains = p.apply(transaction(), own, values, balances, sources)
        self.assertIn(gains[0]['num'], (11400, 12000, 12600, 13200, 13800))
        self.assertEqual(balances[2], gains[0]['num'])
        self.assertEqual(balances[4], 970)
        self.assertEqual(sources[2], 15009)
        self.assertEqual(p.render_into({})[25009]['extension'], 'preserve')
        self.assertEqual(p._provider_updates[15009]['last_fatigue_recover_time'], 20)

    def test_batch_is_one_atomic_intent_and_wire_reverse(self):
        values, own, balances, sources = fixture()
        tx = transaction(2010305, 3, True)
        p = battle.Projector(values)
        p.apply(tx, own, values, balances, sources)
        groups = p.response['drop_groups']
        self.assertEqual([g['battle_times'] for g in groups], [3, 2, 1])
        self.assertEqual(balances[40301], sum(g['gain_list'][0]['num'] for g in groups))
        self.assertEqual(balances[4], 910)
        row = next(r for r in p._provider['daily_battle_list'] if r['id'] == 2010305)
        self.assertEqual(row['clear_times'], 4)
        self.assertEqual(battle.account_experience_reward(tx), 90)
        self.assertEqual(battle.task_progress(tx, {})[6002], 3)
        self.assertEqual(battle.task_progress(tx, {})[6007], 90)

    def test_seed_replay_is_identical_and_preview_detached(self):
        values, own, balances, sources = fixture()
        tx = transaction(2030093, 3, True)
        before = deepcopy((values, own, balances, sources))
        p, q = battle.Projector(values), battle.Projector(values)
        trial, candidate, _, _ = p.preview(tx, own, values)
        self.assertEqual((values, own, balances, sources), before)
        q.apply(tx, own, values, balances, sources)
        self.assertEqual(trial.response, q.response)
        for group in q.response['drop_groups']:
            self.assertEqual(len(group['gain_list']), 5)
            self.assertTrue(all(x['num'] == 1 for x in group['gain_list']))
        detached = q.response
        detached['drop_groups'].clear()
        self.assertEqual(len(q.response['drop_groups']), 3)

    def test_insufficient_fatigue_leaves_everything_unchanged(self):
        values, own, balances, sources = fixture()
        balances[4] = 29
        p = battle.Projector(values)
        before = deepcopy((values, own, balances, sources, p.__dict__))
        with self.assertRaisesRegex(ValueError, 'fatigue-insufficient'):
            p.apply(transaction(), own, values, balances, sources)
        self.assertEqual((values, own, balances, sources, p.__dict__), before)

    def test_inventory_overflow_rejects_whole_batch(self):
        values, own, balances, sources = fixture()
        balances[40301] = 0xFFFFFFFF - 200
        sources[40301] = 17009
        p = battle.Projector(values)
        before = deepcopy((own, balances, sources, p.__dict__))
        with self.assertRaisesRegex(ValueError, 'inventory-overflow'):
            p.apply(transaction(2010305, 3, True), own, values, balances, sources)
        self.assertEqual((own, balances, sources, p.__dict__), before)

    def test_duplicate_and_conflict_do_not_double_spend(self):
        values, own, balances, sources = fixture()
        p = battle.Projector(values)
        tx = transaction()
        p.apply(tx, own, values, balances, sources)
        before = deepcopy((own, balances, sources, p.__dict__))
        with self.assertRaisesRegex(ValueError, 'battle-duplicate'):
            p.apply(tx, own, values, balances, sources)
        self.assertEqual((own, balances, sources, p.__dict__), before)

    def test_sweep_requires_prior_clear_and_level(self):
        values, *_ = fixture()
        for row in values[25009]['daily_battle_list']:
            if row['id'] == 2010105:
                row['clear_times'] = 0
        self.assertTrue(battle.entry_allowed(values, 2010105))
        self.assertFalse(battle.entry_allowed(values, 2010105, sweep=True))
        values[23009]['total_exp'] = 0
        self.assertFalse(battle.entry_allowed(values, 2010105))
        self.assertIn(2010105, battle.allowed_targets(values)['resource_battle'])

    def test_prerequisite_and_duplicate_progress_fail(self):
        values, *_ = fixture()
        values[25009]['daily_battle_list'] = [r for r in values[25009]['daily_battle_list'] if r['id'] != 2010104]
        self.assertFalse(battle.entry_allowed(values, 2010105))
        values, *_ = fixture()
        values[25009]['daily_battle_list'].append(deepcopy(values[25009]['daily_battle_list'][0]))
        self.assertFalse(battle.entry_allowed(values, 2010105))

    def test_unknown_and_bad_intents_fail(self):
        self.assertIsNone(battle.make_transaction(2020055, 123, 20))
        self.assertIsNone(battle.make_transaction(2010105, 123, 20, battle_times=11))
        self.assertIsNone(battle.make_transaction(2010105, 123, 20, hero_ids=[1, 1]))
        tx = transaction()
        tx['request']['gain_list'] = [{'id': 1, 'num': 100}]
        with self.assertRaises(ValueError):
            battle.validate_intent(tx)
        tx = transaction()
        tx['request']['rng_seed'] = 'g' * 32
        with self.assertRaises(ValueError):
            battle.validate_intent(tx)

    def test_unowned_hero_and_source_conflict_are_atomic(self):
        values, own, balances, sources = fixture()
        tx = transaction()
        tx['request']['hero_ids'] = [1084]
        p = battle.Projector(values)
        before = deepcopy((own, balances, sources, p.__dict__))
        with self.assertRaisesRegex(ValueError, 'hero-not-owned'):
            p.apply(tx, own, values, balances, sources)
        self.assertEqual((own, balances, sources, p.__dict__), before)
        tx['request']['hero_ids'] = []
        balances[2], sources[2] = 0, 17009
        with self.assertRaisesRegex(ValueError, 'source-invalid'):
            p.apply(tx, own, values, balances, sources)

    def test_probability_and_weight_boundaries(self):
        class Fixed:
            def __init__(self, value):
                self.value = value
            def randrange(self, total):
                return self.value % total
        factor = rules.STAGES[2010305]
        self.assertEqual(battle._draw(factor, Fixed(0)), [{'id': 40301, 'num': 143}])
        self.assertEqual(battle._draw(factor, Fixed(99)), [{'id': 40301, 'num': 173}])
        deity = rules.STAGES[2010705]
        self.assertEqual(battle._draw(deity, Fixed(99)), [{'id': 40802, 'num': 3}, {'id': 40803, 'num': 3}])
        self.assertEqual(len(battle._draw(deity, Fixed(0))), 4)

    def test_clock_and_progress_overflow_are_atomic(self):
        values, own, balances, sources = fixture()
        values[15009]['last_fatigue_recover_time'] = 21
        with self.assertRaisesRegex(ValueError, 'clock-invalid'):
            battle.Projector(values).apply(transaction(), own, values, balances, sources)
        values[15009]['last_fatigue_recover_time'] = 10
        for row in values[25009]['daily_battle_list']:
            if row['id'] == 2010305:
                row['clear_times'] = 0xFFFFFFFE
        with self.assertRaisesRegex(ValueError, 'clear-times-overflow'):
            battle.Projector(values).apply(transaction(2010305, 3, True), own, values, balances, sources)

    def test_owned_hero_receives_cumulative_exp_and_other_heroes_preserved(self):
        from v5_server.business import h07_character_growth_rules as growth
        values, own, balances, sources = fixture()
        ident = next(iter(growth.HERO_RULES))
        own['hero_info_list'] = [{'unlock': 1, 'hero_base_info': {
            'id': ident, 'exp': 0, 'level': 1, 'break_level': 0}}]
        tx = transaction(2010305, 3, True)
        tx['request']['hero_ids'] = [ident]
        p = battle.Projector(values)
        p.apply(tx, own, values, balances, sources)
        self.assertEqual(own['hero_info_list'][0]['hero_base_info']['exp'], 180)
        self.assertGreaterEqual(own['hero_info_list'][0]['hero_base_info']['level'], 1)

    def test_account_level_crossing_returns_fatigue_from_shared_table(self):
        values, own, balances, sources = fixture()
        # Stage 5 requires level 50; stop 1 EXP below the level-51 boundary.
        values[23009]['total_exp'] = sum(tasks.USER_LEVEL_EXP[:50]) - 1
        old = tasks.level_for_total_exp(values[23009]['total_exp'])
        new = tasks.level_for_total_exp(values[23009]['total_exp'] + 30)
        self.assertGreater(new, old)
        expected = sum(tasks.FATIGUE_UPGRADE_REWARD[level - 1] for level in range(old + 1, new + 1))
        p = battle.Projector(values)
        p.apply(transaction(), own, values, balances, sources)
        self.assertEqual(balances[4], 970 + expected)


if __name__ == '__main__':
    unittest.main()
