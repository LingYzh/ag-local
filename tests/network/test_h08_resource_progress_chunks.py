from copy import deepcopy
import unittest

from v5_server.business.h07_gear_rpc import with_chapter_progress


class ResourceChunkTests(unittest.TestCase):
    def test_resource_chunks_keep_every_family_and_identical_duplicates(self):
        rows = [{'id': stage, 'clear_times': 1} for stage in (2010105, 2030023, 2020055)]
        records = [{'command': 25009, 'values': {'daily_battle_list': [row]}}
                   for row in rows + [rows[0]]]
        before = deepcopy(records)
        result = with_chapter_progress({25009: records[-1]['values']}, records)
        self.assertEqual(result[25009]['daily_battle_list'], rows)
        self.assertEqual(records, before)

    def test_conflicting_resource_history_is_rejected(self):
        records = [{'command': 25009, 'values': {'daily_battle_list': [
            {'id': 2010105, 'clear_times': count}]}} for count in (1, 2)]
        with self.assertRaisesRegex(ValueError, 'conflict'):
            with_chapter_progress({}, records)

    def test_chapter_and_resources_are_independent(self):
        records = [
            {'command': 25009, 'values': {'daily_battle_list': [{'id': 2010105, 'clear_times': 3}]}},
            {'command': 24009, 'values': {'user_chapter_list': [{'id': 1030101, 'clear_times': 2}]}},
        ]
        result = with_chapter_progress({123: {'keep': True}}, records)
        self.assertEqual(set(result), {123, 24009, 25009})
        self.assertEqual(result[123], {'keep': True})


if __name__ == '__main__':
    unittest.main()
