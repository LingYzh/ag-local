from copy import deepcopy
import unittest

from v5_server.business import h09_teaching_progress as progress


class TeachingProgressTests(unittest.TestCase):
    def test_all_members_first_repeat_and_detached_shared_providers(self):
        values = progress.fresh_providers()
        self.assertEqual((len(progress.BASE_IDS), len(progress.HERO_IDS)), (11, 84))
        self.assertEqual(progress.completed_hero_count(values[47003]), 0)
        for ident in sorted(progress.MEMBER_IDS):
            before = deepcopy(values)
            first = progress.apply_win(ident, values)
            self.assertEqual(values, before)
            self.assertTrue(first['first'])
            self.assertEqual(first['clear_times'], 1)
            expected = ([{'id': 1, 'num': 25}, {'id': 2, 'num': 2000}]
                        if ident in progress.BASE_IDS else
                        [{'id': 1, 'num': 30}, {'id': 2, 'num': 3000}])
            self.assertEqual(first['rewards'], expected)
            values[first['command']] = first['provider']
            again = progress.apply_win(ident, values)
            self.assertFalse(again['first'])
            self.assertEqual(again['rewards'], [])
            self.assertEqual(again['clear_times'], 2)
            values[again['command']] = again['provider']
        self.assertEqual(progress.completed_hero_count(values[47003]), 84)
        self.assertTrue(all(progress.clear_times(ident, values) == 2 for ident in progress.MEMBER_IDS))

    def test_missing_inherited_is_unknown_but_proven_fresh_is_zero(self):
        self.assertIsNone(progress.clear_times(4020007, {}))
        self.assertIsNone(progress.completed_hero_count(None))
        with self.assertRaisesRegex(ValueError, 'inherited-progress-unknown'):
            progress.apply_win(4031170, {})
        self.assertEqual(progress.clear_times(4031170, {}, fresh=True), 0)
        self.assertEqual(progress.apply_win(4031170, {}, fresh=True)['rewards'],
                         [{'id': 1, 'num': 30}, {'id': 2, 'num': 3000}])
        # A present provider proves the existing missing-member zero convention;
        # omitted repeated fields are the real Codec representation of [].
        self.assertEqual(progress.clear_times(4031170, {47003: {}}), 0)
        self.assertEqual(progress.clear_times(4020007, {47001: {}}), 0)

    def test_exact_native_owner_orphan_and_unknown_rows(self):
        values = {47003: {'hero_teaching_list': [
            {'hero_id': 1170, 'stage_list': [{'id': 4031170, 'clear_times': 7}]},
            {'hero_id': 1084, 'stage_list': [{'id': 4031170, 'clear_times': 5}]},
            {'hero_id': 99999, 'stage_list': [{'id': 6020304, 'clear_times': 99}]},
        ]}}
        self.assertEqual(progress.completed_hero_count(values[47003]), 1)
        self.assertEqual(progress.clear_times(4031170, values), 7)
        updated = progress.apply_win(4031170, values)
        self.assertEqual(updated['provider']['hero_teaching_list'][1:],
                         values[47003]['hero_teaching_list'][1:])
        self.assertEqual(updated['rewards'], [])
        for ident in (6020304, True, 1):
            with self.subTest(ident=ident), self.assertRaisesRegex(ValueError, 'stage-not-member'):
                progress.apply_win(ident, values)

    def test_bad_counts_duplicate_and_overflow_do_not_mutate(self):
        base = {'base_stage_list': [{'id': 4020007, 'clear_times': 0xffffffff}]}
        original = deepcopy(base)
        with self.assertRaisesRegex(ValueError, 'overflow'):
            progress.apply_win(4020007, {47001: base})
        self.assertEqual(base, original)
        for bad in ({'base_stage_list': [{'id': 4020007, 'clear_times': True}]},
                    {'base_stage_list': [{'id': 4020007, 'clear_times': 0}] * 2},
                    {'base_stage_list': [], 'unknown': 1}):
            with self.assertRaises(ValueError):
                progress.validate_provider(47001, bad)
        for bad in (1, None, 'yes'):
            with self.assertRaisesRegex(ValueError, 'context-invalid'):
                progress.clear_times(4020007, {}, fresh=bad)


if __name__ == '__main__':
    unittest.main()
