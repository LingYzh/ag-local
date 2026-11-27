from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from unittest import TestCase

from tests.network.test_h08_item_grants import _own, _values
from v5_server.business import h09_tower_data as data
from v5_server.business import h09_tower_grants as bridge
from v5_server.business import h08_item_grant_rules as rules
from v5_server.business.h08_hero_choice import DEFAULT_PORTRAITS


class TowerGrantTests(TestCase):
    def test_all_200_exact_stage_drops_route_with_real_instance_types(self):
        # Pure grant fixtures, not player ownership/progression or SQL victories.
        own, values = _own(), _values()
        for stage in sorted(data.STAGE_IDS):
            with self.subTest(stage=stage):
                counts = bridge.instance_counts(stage)
                before = deepcopy((own, values))
                result = bridge.grant_stage(own, values, stage, 1794800000,
                    equipment_uids=list(range(100, 100 + counts['equipment'])),
                    servant_uids=list(range(200, 200 + counts['servant'])))
                self.assertEqual((own, values), before)
                self.assertEqual(result['configured_rewards'], data.get_stage(stage)['rewards'])
                self.assertEqual(result['reward_list'], result['configured_rewards'])
                self.assertNotIn(12, result['wallet_rewards'])
                if counts['equipment']:
                    rows = result['provider_updates'][13009]['equip_list']
                    self.assertEqual(len(rows), counts['equipment'])
                    self.assertEqual({r['prefab_id'] for r in rows},
                        {r['id'] for r in result['configured_rewards'] if rules.ITEM_RULES.get(r['id'], {}).get('type') == 7})
                if counts['servant']:
                    self.assertEqual(len(result['provider_updates'][46011]['servant_list']), counts['servant'])

    def test_hero_first_acquisition_and_duplicate_use_original_owners(self):
        own, values = _own(), _values()
        first = bridge.grant_stage(own, values, 4010060, 1794800000)
        hero = next(r for r in first['own']['hero_info_list'] if r['hero_base_info']['id'] == 1139)
        self.assertEqual(hero['unlock'], 1)
        self.assertTrue(any(r['id'] == DEFAULT_PORTRAITS[1139] for r in first['provider_updates'][32009]['icon_list']))
        self.assertTrue(any(command == 14007 and body['hero']['hero_base_info']['id'] == 1139
            for command, _, body in first['notifications']))
        values.update(first['provider_updates'])
        duplicate = bridge.grant_stage(first['own'], values, 4010060, 1794800001)
        self.assertIn({'id': 11139, 'num': 30}, duplicate['reward_list'])
        self.assertEqual(next(r['num'] for r in duplicate['own']['piece_list'] if r['id'] == 1139), 30)
        self.assertEqual(duplicate['own']['hero_info_list'], first['own']['hero_info_list'])
        source = Path(__file__).resolve().parents[2] / bridge.RULES_DOCUMENT['duplicate_source']['path']
        self.assertEqual(sha256(source.read_bytes()).hexdigest(), bridge.RULES_DOCUMENT['duplicate_source']['sha256'])

    def test_exact_native_equipment_rows_and_bad_allocations_are_atomic(self):
        for ident in (510005, 520005, 530005):
            row = data.get_reward_row(ident)['row']
            self.assertEqual(row['type'], rules.ITEM_RULES[ident]['type'])
            self.assertEqual(rules.ITEM_RULES[ident]['prefab_id'], ident)
        own, values = _own(), _values()
        stage = next(i for i in sorted(data.STAGE_IDS) if bridge.instance_counts(i)['equipment'])
        before = deepcopy((own, values))
        for bad in ([], [True], [0], [2**32]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                bridge.grant_stage(own, values, stage, 1794800000, equipment_uids=bad)
            self.assertEqual((own, values), before)
        for ident in (True, 0, 4010201):
            with self.subTest(ident=ident), self.assertRaises((TypeError, ValueError)):
                bridge.grant_stage(own, values, ident, 1794800000)
