from hashlib import sha256
import json
from pathlib import Path
import unittest

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h09_tower_data as data
from v5_server.business import h09_newbie_v3_tasks as tasks

ROOT = Path(__file__).resolve().parents[2]


def native_rows(path, name):
    table = plain(read_constant_return(name, (ROOT / path).read_bytes()))
    return {row['id']: row for row in table.values()
            if type(row) is dict and type(row.get('id')) is int}


class TowerCatalogTests(unittest.TestCase):
    def test_exact_source_pins_and_all_native_stage_area_rows(self):
        self.assertEqual(data.DATA_SHA256, '1bcee9332a6de0898028a8a48ccd6122e76b9aca34ce16ef3ae2556152909572')
        for path, digest in data.get_source_pins().items():
            raw = (ROOT / path).read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), digest, path)
            if path.endswith('.lua.bytes'):
                manifest = json.loads((ROOT / path).with_name('manifest.json').read_text(encoding='utf-8'))
                self.assertEqual(manifest['source_sha256'], data.BUNDLE_SHA256)
                self.assertIs(manifest['lua_executed'], False)
                self.assertIs(manifest['client_started'], False)
                name = Path(path).name.removesuffix('.bytes')
                row = next(row for row in manifest['assets'] if row['name'] == name)
                self.assertTrue(row['found'])
                self.assertEqual(row['sha256'], digest)
        chapters = native_rows('qa/h07/newbie-seizure-static-20261116/ChapterCfg.lua.bytes', 'ChapterCfg')
        stages = native_rows('qa/h07/newbie-core-producers-static-20261116/BattleTowerStageCfg.lua.bytes', 'BattleTowerStageCfg')
        self.assertEqual(data.STAGE_IDS, frozenset(range(4010001, 4010201)))
        self.assertEqual(len(data.AREA_IDS), 20)
        members = set()
        for ident in data.AREA_IDS:
            area = data.get_area(ident)
            self.assertEqual(area, chapters[ident])
            self.assertEqual(area['type'], 7)
            self.assertEqual(len(area['section_id_list']), 10)
            members.update(area['section_id_list'])
            for stage in area['section_id_list']:
                self.assertEqual(data.area_for_stage(stage), ident)
                self.assertEqual(data.get_stage(stage)['native'], stages[stage])
        self.assertEqual(members, data.STAGE_IDS)

    def test_all_frozen_graph_rewards_and_modern_task_pairs_match_exactly(self):
        graph = json.loads((ROOT / 'qa/upstream-20261109/v5_server/new_player_cfg.json').read_text(encoding='utf-8'))
        drops = json.loads((ROOT / 'qa/upstream-20261109/v5_server/drop_cfg.json').read_text(encoding='utf-8'))
        seen = set()
        for ident in data.STAGE_IDS:
            row = data.get_stage(ident)
            self.assertEqual(row['apc_graph'], graph['stages'][str(ident)])
            lib = drops[str(row['native']['drop_lib_id'])]
            self.assertFalse(lib['random'] or lib['weight'] or lib['weight_count'])
            self.assertTrue(all(chance == 100 for _item, _amount, chance in lib['base']))
            expected = {}
            for item, amount, _chance in lib['base']:
                expected[item] = expected.get(item, 0) + amount
            self.assertEqual(row['rewards'], [{'id': item, 'num': amount}
                for item, amount in sorted(expected.items())])
            seen.update(expected)
        self.assertEqual(data.REWARD_ITEM_IDS, seen)
        for ident in seen:
            self.assertEqual(data.get_reward_row(ident)['row']['id'], ident)
        pairs = [tasks.native_task(ident)['additional_parameter'] for ident in tasks.ALL_IDS
                 if tasks.native_task(ident)['condition'] == 442]
        self.assertEqual(len(pairs), 25)
        for area, stage in pairs:
            self.assertIn(stage, data.get_area(area)['section_id_list'])

    def test_getters_are_strict_detached_and_unknown_stays_unknown(self):
        stage = data.get_stage(4010001)
        stage['native']['level'] = 0
        stage['rewards'][0]['num'] = 0
        self.assertEqual(data.get_stage(4010001)['native']['level'], 20)
        self.assertTrue(all(row['num'] > 0 for row in data.get_stage(4010001)['rewards']))
        self.assertIsNone(data.get_stage(0))
        self.assertIsNone(data.area_for_stage(999999))
        for getter in (data.get_stage, data.get_area, data.get_reward_row):
            for invalid in (True, '4010001', 4010001.0):
                with self.assertRaises(TypeError):
                    getter(invalid)


if __name__ == '__main__':
    unittest.main()
