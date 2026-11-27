from copy import deepcopy
import unittest

from v5_server.business import h09_osiris_seed as seed


class OsirisSeedTests(unittest.TestCase):
    def test_proto_omitted_empty_repeated_fields_keep_present_empty_distinct_from_unknown(self):
        self.assertIsNone(seed.normalize_stage_provider(None))
        self.assertEqual(seed.normalize_stage_provider({}),
                         {'pass_stages': [], 'pass_chapters': []})
        self.assertEqual(seed.validate_provider({'activity_id': 323801, 'point': 0}),
                         {'activity_id': 323801, 'point': 0, 'reward_list': []})
        for provider in ({'activity_id': 323801}, {'point': 0},
                         {'activity_id': 323801, 'point': 0, 'reward_list': None}):
            with self.subTest(provider=provider), self.assertRaises(ValueError):
                seed.validate_provider(provider)
        for provider in ({'extra': []}, {'pass_stages': None}, {'pass_chapters': 0}):
            with self.subTest(provider=provider), self.assertRaises(ValueError):
                seed.normalize_stage_provider(provider)

    def test_multiplexed_seed_never_merges_ash_or_other_activities(self):
        ash = {'command': 60201, 'values': {'activity_id': 3639701,
               'point': 97, 'reward_list': [363970101]}}
        own = {'command': 60201, 'values': {'activity_id': 323801,
               'point': 2, 'reward_list': [32380102, 32380101]}}
        unknown = {'command': 60201, 'values': {'activity_id': 9999, 'point': 800}}
        records = [ash, own, unknown]
        before = deepcopy(records)
        result = seed.metadata(records)
        self.assertEqual(result, {'version': 1, 'point_provider': {
            'activity_id': 323801, 'point': 2, 'reward_list': [32380101, 32380102]}})
        self.assertEqual(records, before)
        result['point_provider']['reward_list'].clear()
        self.assertEqual(records, before)

    def test_missing_provider_stays_unknown(self):
        values = {60201: {'activity_id': 3639701, 'point': 100, 'reward_list': []},
                  seed.SEED_KEY: seed.metadata([])}
        self.assertIsNone(seed.read_metadata(values))
        self.assertEqual(values[60201]['point'], 100)

    def test_duplicate_and_malformed_own_rows_fail(self):
        base = {'activity_id': 323801, 'point': 0, 'reward_list': []}
        row = {'command': 60201, 'values': base}
        with self.assertRaises(ValueError):
            seed.select_seed_provider([row, deepcopy(row)])
        bad = [dict(base, point=True), dict(base, point=19),
               dict(base, activity_id=True), dict(base, reward_list=[32380101, 32380101]),
               dict(base, reward_list=[363970101]), dict(base, injected=1)]
        for provider in bad:
            with self.subTest(provider=provider), self.assertRaises(ValueError):
                seed.validate_provider(provider)

    def test_metadata_is_exact_versioned_and_detached(self):
        provider = {'activity_id': 323801, 'point': 1, 'reward_list': [32380101]}
        values = {seed.SEED_KEY: {'version': 1, 'point_provider': provider}}
        result = seed.read_metadata(values)
        result['reward_list'].clear()
        self.assertEqual(provider['reward_list'], [32380101])
        for document in (None, {}, {'version': True, 'point_provider': None},
                         {'version': 1, 'point_provider': None, 'extra': 0}):
            with self.subTest(document=document), self.assertRaises(ValueError):
                seed.read_metadata({seed.SEED_KEY: document})


if __name__ == '__main__':
    unittest.main()
