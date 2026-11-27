from copy import deepcopy
from unittest import TestCase

from v5_server.business import h09_tower_tasks as tasks
from v5_server.business import h09_tower_data as data


class TowerTaskTests(TestCase):
    def test_all_58_native_rows_derive_only_their_real_area_prefix(self):
        self.assertEqual(len(tasks.TASKS), 58)
        for area in sorted(data.AREA_IDS):
            stages = data.get_area(area)['section_id_list']
            for index, stage in enumerate(stages):
                result = tasks.lower_bounds({'info_list': [{'area': area, 'stage': stage}]})
                for ident, row in tasks.TASKS.items():
                    if row['condition'] == 440:
                        self.assertEqual(result[ident], index + 1)
                    else:
                        expected_area, expected_stage = row['additional_parameter']
                        expected = expected_area == area and stages.index(expected_stage) <= index
                        self.assertEqual(result[ident], int(expected))

    def test_unknown_empty_zero_and_multiple_areas_are_distinct(self):
        self.assertEqual(tasks.lower_bounds(None), {})
        self.assertEqual(set(tasks.lower_bounds({'info_list': []}).values()), {0})
        provider = {'info_list': [{'area': area, 'stage': 0} for area in sorted(data.AREA_IDS)]}
        self.assertEqual(set(tasks.lower_bounds(provider).values()), {0})
        provider = {'info_list': [{'area': area, 'stage': data.get_area(area)['section_id_list'][-1]}
                                  for area in sorted(data.AREA_IDS)]}
        result = tasks.lower_bounds(provider)
        self.assertTrue(all(value == (200 if tasks.TASKS[ident]['condition'] == 440 else 1)
                            for ident, value in result.items()))
        with self.assertRaises(ValueError):
            tasks.lower_bounds({'info_list': [{'area': 4010101, 'stage': 4010011}]})

    def test_claimed_expired_and_large_progress_are_preserved_without_creation(self):
        ids = sorted(tasks.TASK_IDS)[:3]
        rows = [dict(id=ident, progress=0, complete_flag=0, expired_timestamp=0) for ident in ids]
        rows[0]['complete_flag'] = 1
        rows[1]['expired_timestamp'] = 99
        rows[2]['progress'] = 500
        before = deepcopy(rows)
        provider = {'info_list': [{'area': area, 'stage': data.get_area(area)['section_id_list'][-1]}
                                  for area in sorted(data.AREA_IDS)]}
        self.assertEqual(tasks.project_rows(provider, rows, 100), before)
        self.assertEqual(rows, before)
        self.assertEqual(tasks.project_rows(provider, [], 100), [])
        bad = deepcopy(rows)
        bad[0]['progress'] = True
        with self.assertRaises(ValueError):
            tasks.project_rows(provider, bad, 100)
