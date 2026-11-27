from hashlib import sha256
import json
from pathlib import Path
import unittest

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h09_teaching_data as data

ROOT = Path(__file__).resolve().parents[2]
CAPTURE = 'qa/resume-20261116/newbie-mode-teaching-static-20261116/capture-4'
EVIDENCE = 'qa/resume-20261116/newbie-mode-teaching-static-20261116/teaching-catalog-evidence.json'
MANIFEST = f'{CAPTURE}/manifest.json'
UPSTREAM = 'qa/upstream-20261109/v5_server'
FROZEN_REVIEW_DOC = 'tests/fixtures/teaching-data-root-review-20261117.frozen.md'
FROZEN_REVIEW_DOC_SHA256 = '32393b2ff685ad58dfb88357083fac980253ad0d9ae1ec130f484d3a5237791b'


def native_rows(asset_name):
    path = ROOT / CAPTURE / f'{asset_name}.lua.bytes'
    table = plain(read_constant_return(asset_name, path.read_bytes()))
    return {
        row['id']: row
        for row in table.values()
        if type(row) is dict and type(row.get('id')) is int
    }


def trace_method_binding(trace, parent_id, method):
    parent = next(row for row in trace if row['prototype'] == parent_id)
    instructions = parent['instructions']
    assignment_index = next(
        index for index, row in enumerate(instructions)
        if row['opcode'] == 'TSETS' and row.get('literal') == method)
    tsets = instructions[assignment_index]
    fnew = instructions[assignment_index - 1]
    if fnew['opcode'] != 'FNEW' or fnew['a'] != tsets['a']:
        raise AssertionError(f'{method} FNEW/TSETS register binding mismatch')
    child = fnew['child_prototype_index']
    child_proto = next(row for row in trace if row['prototype'] == child)
    return fnew, tsets, child_proto['instructions']


class TeachingCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = json.loads((ROOT / EVIDENCE).read_text(encoding='utf-8'))
        cls.manifest = json.loads((ROOT / MANIFEST).read_text(encoding='utf-8'))
        cls.hero_stages = native_rows('BattleHeroTeachStageCfg')
        cls.base_stages = native_rows('BattleBaseTeachStageCfg')
        cls.chapters = native_rows('ChapterCfg')
        cls.chapter_clients = native_rows('ChapterClientCfg')
        cls.drops = native_rows('DropCfg')
        cls.standard_systems = native_rows('HeroStandardSystemCfg')
        cls.heroes = native_rows('HeroCfg')
        cls.skills = native_rows('HeroSkillCfg')
        cls.trial_system = json.loads(
            (ROOT / UPSTREAM / 'trial_system_data.json').read_text(encoding='utf-8'))

    def test_bundle_capture_directory_and_all_source_pins_are_exact(self):
        self.assertEqual(
            data.BUNDLE_SHA256,
            'd39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019')
        self.assertEqual(data.DATA_SHA256,
                         'fa21fe2629c300ad429979c5a2d69a3f59b38c3d3b2c7228a68a4dc1624d133c')
        self.assertEqual(self.manifest['source_sha256'], data.BUNDLE_SHA256)
        self.assertIs(self.manifest['lua_executed'], False)
        self.assertIs(self.manifest['client_started'], False)
        self.assertEqual(len(self.manifest['assets']), 37)
        self.assertTrue(all(row['found'] is True for row in self.manifest['assets']))

        pins = data.get_source_pins()
        self.assertEqual(len(pins), 88)
        for relative_path, expected in pins.items():
            if relative_path == 'docs/refactor/teaching-data-root-review-20261117.md':
                # The review document was later revised. Verify its frozen
                # source bytes from the matching conversation's original
                # apply_patch record; keep the live review document intact.
                frozen = ROOT / FROZEN_REVIEW_DOC
                self.assertEqual(sha256(frozen.read_bytes()).hexdigest(), expected)
                self.assertEqual(expected, FROZEN_REVIEW_DOC_SHA256)
                self.assertTrue((ROOT / relative_path).is_file())
                continue
            raw = (ROOT / relative_path).read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), expected, relative_path)

        byte_paths = {path for path in pins if path.startswith(CAPTURE + '/')
                      and path.endswith('.lua.bytes')}
        trace_paths = {path for path in pins if path.startswith(CAPTURE + '/')
                      and path.endswith('.lua.traces.json')}
        self.assertEqual(len(byte_paths), 37)
        self.assertEqual(len(trace_paths), 36)
        for row in self.manifest['assets']:
            byte_path = f"{CAPTURE}/{row['name']}.bytes"
            self.assertEqual(pins[byte_path], row['sha256'])
            if row.get('trace_sha256'):
                trace_path = f"{CAPTURE}/{row['name']}.traces.json"
                self.assertEqual(pins[trace_path], row['trace_sha256'])

        extractor_path = (
            'qa/resume-20261116/newbie-mode-teaching-static-20261116/extract_static.py')
        self.assertEqual(self.manifest['extractor_sha256'], pins[extractor_path])
        self.assertEqual(pins[EVIDENCE], '234cf057908b1bd70ff09cf3e85f5997650fac4fbdb78ec5cc22288fed6a6b89')
        self.assertIn('qa/resume-20261117/teaching-root-method-bindings.json', pins)
        self.assertIn('docs/refactor/teaching-data-root-review-20261117.md', pins)
        for name, source in self.evidence['source_pins']['native_assets'].items():
            path = f"{CAPTURE}/{name}.bytes"
            self.assertEqual(pins[path], source['sha256'])
        for name, source in self.evidence['source_pins']['frozen_upstream_files'].items():
            path = f'{UPSTREAM}/{name}'
            self.assertEqual(pins[path], source['sha256'])

    def test_full_stage_catalog_matches_native_rows_and_real_membership(self):
        self.assertEqual(len(data.HERO_STAGE_IDS), 84)
        self.assertEqual(len(data.BASE_STAGE_IDS), 12)
        self.assertEqual(len(data.STAGE_IDS), 96)
        self.assertEqual(data.HERO_STAGE_IDS, frozenset(self.hero_stages))
        self.assertEqual(data.BASE_STAGE_IDS, frozenset(self.base_stages))
        self.assertEqual(data.CHAPTER_IDS, frozenset({402, 403}))
        self.assertEqual(data.CHAPTER_CLIENT_IDS, frozenset({402}))

        for stage_id in sorted(data.STAGE_IDS):
            row = data.get_stage(stage_id)
            if stage_id in self.hero_stages:
                native = self.hero_stages[stage_id]
                kind, stage_type = 'hero', 13
                template = 'BattleHeroTeachStageTemplate'
                enum = 'STAGE_TYPE_HERO_TEACHING'
            else:
                native = self.base_stages[stage_id]
                kind, stage_type = 'base', 12
                template = 'BattleBaseTeachStageTemplate'
                enum = 'STAGE_TYPE_BASE_TEACHING'
            self.assertEqual(row['native'], native)
            self.assertEqual(row['id'], stage_id)
            self.assertEqual(row['dest'], stage_id)
            self.assertEqual((row['kind'], row['type']), (kind, stage_type))
            self.assertEqual((row['template'], row['factory_enum']), (template, enum))
            self.assertEqual(row['level'], native['monster_level'])
            self.assertIsNone(row['cost'])
            self.assertEqual(row['cost_status'], 'native-field-absent')
            self.assertNotIn('cost', native)
            getters = row['template_getters']
            self.assertEqual(getters['GetDest']['value'], stage_id)
            self.assertEqual(getters['GetStageId']['value'], stage_id)
            self.assertEqual(getters['GetType']['symbol'], enum)
            self.assertEqual(getters['GetMap'], {
                'value': native['map'], 'source_field': 'map', 'additional_return': False})
            self.assertEqual(getters['GetAILevel']['value'], native['ai_level'])
            self.assertEqual(getters['GetEnemyLevel']['value'], native['monster_level'])
            self.assertEqual(getters['GetCost']['value'], 0)
            self.assertEqual(getters['GetCost']['inherited_from'], 'BattleBaseStageTemplate')

            expected_chapters = sorted(
                chapter_id for chapter_id, chapter in self.chapters.items()
                if stage_id in chapter.get('section_id_list', []))
            self.assertEqual(row['chapter_membership']['chapter_ids'], expected_chapters)
            self.assertEqual(
                row['chapter_membership']['status'],
                'member' if expected_chapters else 'absent-from-pinned-native-ChapterCfg')
            if expected_chapters:
                self.assertEqual(self.chapters[expected_chapters[0]]['type'], stage_type)

            drop_id = native['drop_lib_id']
            if drop_id:
                self.assertEqual(row['drop'], self.drops[drop_id])
                self.assertEqual(row['drop_status'], 'resolved')
                self.assertEqual(row['rewards'], self.drops[drop_id]['base_drop'])
            else:
                self.assertIsNone(row['drop'])
                self.assertIsNone(row['rewards'])
                self.assertEqual(row['drop_status'], 'no-drop-library-reference')

        self.assertEqual(data.get_chapter(402), self.chapters[402])
        self.assertEqual(data.get_chapter(403), self.chapters[403])
        self.assertEqual(data.get_chapter_client(402), self.chapter_clients[402])
        self.assertEqual(data.get_chapter(402)['level'], 1)
        self.assertEqual(data.get_chapter(403)['level'], 1)
        self.assertEqual(data.get_chapter_client(402)['level'], 5)

        orphan = data.get_stage(6020304)
        self.assertEqual(orphan['type'], 12)
        self.assertEqual(orphan['chapter_membership']['chapter_ids'], [])
        self.assertEqual(orphan['chapter_membership']['status'],
                         'absent-from-pinned-native-ChapterCfg')
        self.assertNotIn(6020304, self.chapters[402]['section_id_list'])
        self.assertEqual(orphan['drop_lib_id'], 0)
        self.assertIsNone(orphan['drop'])
        self.assertIsNone(orphan['rewards'])

    def test_all_hero_list_refs_resolve_to_complete_npc_skill_and_xp_rows(self):
        self.assertEqual(len(data.NPC_IDS), 84)
        self.assertEqual(len(data.get_catalog()['npc_references']), 103)
        expected_references = self.evidence['battle_npc_references']
        found_references = []
        found_stage_players = []
        active_skill_ids = set()

        for stage_id in sorted(data.STAGE_IDS):
            stage = data.get_stage(stage_id)
            source_rows = self.hero_stages if stage_id in self.hero_stages else self.base_stages
            native = source_rows[stage_id]
            expected = [ref for ref in expected_references if ref['stage_id'] == stage_id]
            self.assertEqual(stage['npc_refs'], expected)
            stage_players = data.get_stage_npcs(stage_id)
            self.assertEqual(len(stage_players), len(expected))
            for ref, player in zip(expected, stage_players):
                self.assertEqual(player['stage_id'], stage_id)
                self.assertEqual(player['slot'], ref['slot'])
                self.assertEqual(
                    native['hero_list'][ref['slot'] - 1],
                    [ref['hero_id'], ref['standard_system_id']])
                npc = data.get_npc(ref['standard_system_id'])
                self.assertEqual(player['npc'], npc)
                self.assertEqual(npc['id'], ref['standard_system_id'])
                self.assertEqual(npc['owner_id'], ref['hero_id'])
                found_references.append(ref)
                found_stage_players.append(player)

        self.assertEqual(found_references, expected_references)
        self.assertEqual(len(found_stage_players), 103)
        self.assertEqual({row['standard_system_id'] for row in found_references},
                         set(data.NPC_IDS))
        self.assertEqual({row['hero_id'] for row in found_references}, set(data.HERO_IDS))

        for npc_id in sorted(data.NPC_IDS):
            npc = data.get_npc(npc_id)
            standard = self.standard_systems[npc_id]
            hero = self.heroes[standard['hero_id']]
            self.assertEqual(npc['standard_system'], standard)
            self.assertEqual(npc['hero_cfg'], hero)
            self.assertEqual(npc['owner_id'], standard['hero_id'])
            expected_skills = [self.skills[skill_id] for skill_id in hero['skills']]
            self.assertEqual(npc['active_skills'], expected_skills)
            active_skill_ids.update(skill['id'] for skill in expected_skills)
            self.assertEqual(npc['hero_level_row'],
                             self.trial_system['level_cfgs'][str(standard['hero_lv'])])
            self.assertEqual(npc['weapon_level_row'],
                             self.trial_system['level_cfgs'][str(standard['weapon_level'])])
            self.assertTrue(all(path in data.get_source_pins()
                                for path in npc['source_paths'].values()))

        self.assertEqual(len(active_skill_ids), 504)
        self.assertEqual(active_skill_ids,
                         set(data.get_catalog()['reference_closure']['active_skill_ids']))
        self.assertEqual(data.get_npc(117001)['standard_system']['skill_lv'], 25)
        self.assertEqual(data.get_trial_level(60),
                         self.trial_system['level_cfgs']['60'])
        self.assertEqual(data.get_trial_level(80),
                         self.trial_system['level_cfgs']['80'])
        self.assertEqual(data.get_trial_level(60),
                         {'hero_exp': 206610, 'weapon_exp': 99800})
        self.assertEqual(data.get_trial_level(80),
                         {'hero_exp': 752610, 'weapon_exp': 199800})

        equipment_fields = (
            'weapon_key', 'equip_list', 'equip_pool_list', 'astrolabe_id',
            'astrolabe_suit_id', 'equip_exclusive_id_list', 'equip_exclusive_lv_list')
        for npc_id in data.NPC_IDS:
            standard = self.standard_systems[npc_id]
            for field in equipment_fields:
                self.assertIn(standard.get(field), (None, '', 0, [], {}))
            self.assertEqual(
                data.get_npc(npc_id)['equipment_closure']['status'],
                'no-nonempty-equipment-references-in-native-standard-system-row')

    def test_template_method_bindings_follow_same_register_fnew_and_child_body(self):
        catalog = data.get_catalog()
        expected_methods = {
            'GetDest': (8, 9, 2),
            'GetStageId': (10, 11, 3),
            'GetType': (12, 13, 4),
            'GetMap': (14, 15, 5),
            'GetAILevel': (16, 17, 6),
            'GetEnemyLevel': (18, 19, 7),
        }
        for template_asset, kind, enum in (
            ('BattleBaseTeachStageTemplate', 'base', 'STAGE_TYPE_BASE_TEACHING'),
            ('BattleHeroTeachStageTemplate', 'hero', 'STAGE_TYPE_HERO_TEACHING'),
        ):
            trace_path = ROOT / CAPTURE / f'{template_asset}.lua.traces.json'
            trace = json.loads(trace_path.read_text(encoding='utf-8'))
            parent = next(row for row in trace if row['prototype'] == 9)
            base_ref = next(row for row in parent['instructions'] if row['pc'] == 2)
            self.assertEqual(base_ref.get('literal'), 'BattleBaseStageTemplate')
            template_binding = catalog['template_method_bindings'][template_asset]
            self.assertEqual(template_binding['source_trace'],
                             trace_path.relative_to(ROOT).as_posix())
            self.assertEqual(template_binding['base_class'], 'BattleBaseStageTemplate')
            self.assertEqual(template_binding['base_class_reference'], {
                'pc': 2, 'prototype': 9})
            catalog_methods = catalog['template_method_bindings'][template_asset]['methods']
            self.assertNotIn('GetCost', catalog_methods)
            for method, (fnew_pc, tsets_pc, child_id) in expected_methods.items():
                with self.subTest(template=template_asset, method=method):
                    fnew, tsets, body = trace_method_binding(trace, 9, method)
                    self.assertEqual((fnew['pc'], tsets['pc']), (fnew_pc, tsets_pc))
                    self.assertEqual(fnew['a'], tsets['a'])
                    self.assertEqual(fnew['child_prototype_index'], child_id)
                    stored = catalog_methods[method]
                    self.assertEqual((stored['parent_prototype'], stored['fnew_pc'],
                                      stored['tsets_pc'],
                                      stored['child_prototype'], stored['register']),
                                     (9, fnew_pc, tsets_pc, child_id, tsets['a']))

                    literals = [row.get('literal') for row in body
                                if row.get('literal') is not None]
                    if method in ('GetDest', 'GetStageId'):
                        self.assertEqual(literals, ['id'])
                        self.assertEqual((body[0]['opcode'], body[0]['a'], body[0]['b']),
                                         ('TGETS', 1, 0))
                        self.assertEqual(body[-1]['a'], 1)
                        self.assertEqual(body[-1]['opcode'], 'RET1')
                    elif method == 'GetType':
                        self.assertEqual(literals, [
                            'BattleConst', 'STAGE_TYPE_NEW', enum])
                        self.assertEqual(body[0]['opcode'], 'GGET')
                        self.assertEqual(body[0]['a'], 1)
                        self.assertTrue(all(row['a'] == row['b'] == 1
                                            for row in body[1:3]))
                        self.assertEqual(body[-1]['a'], 1)
                        self.assertEqual(body[-1]['opcode'], 'RET1')
                    elif method == 'GetMap':
                        self.assertEqual(literals, ['cfg', 'map'])
                        self.assertEqual((body[0]['opcode'], body[0]['a'], body[0]['b']),
                                         ('TGETS', 1, 0))
                        self.assertEqual((body[1]['opcode'], body[1]['a'], body[1]['b']),
                                         ('TGETS', 1, 1))
                        false_rows = [row for row in body if row['opcode'] == 'KPRI']
                        self.assertEqual(len(false_rows), 1)
                        self.assertEqual(false_rows[0]['a'], 2)
                        self.assertEqual(false_rows[0]['d'], 1)
                        self.assertEqual(body[-1]['opcode'], 'RET')
                        self.assertEqual(body[-1]['a'], 1)
                        self.assertEqual(body[-1]['c'], 3)
                    elif method == 'GetAILevel':
                        self.assertEqual(literals, ['cfg', 'ai_level'])
                        self.assertEqual((body[0]['a'], body[0]['b']), (1, 0))
                        self.assertEqual((body[1]['a'], body[1]['b']), (1, 1))
                        self.assertEqual(body[-1]['a'], 1)
                        self.assertEqual(body[-1]['opcode'], 'RET1')
                    elif method == 'GetEnemyLevel':
                        self.assertEqual(literals, ['cfg', 'monster_level'])
                        self.assertEqual((body[0]['a'], body[0]['b']), (1, 0))
                        self.assertEqual((body[1]['a'], body[1]['b']), (1, 1))
                        self.assertEqual(body[-1]['a'], 1)
                        self.assertEqual(body[-1]['opcode'], 'RET1')

            for stage_id in (4020001, 4031011):
                if data.get_stage(stage_id)['kind'] != kind:
                    continue
                getters = data.get_stage(stage_id)['template_getters']
                self.assertEqual(getters['GetDest']['value'], stage_id)
                self.assertEqual(getters['GetStageId']['value'], stage_id)
                self.assertEqual(getters['GetType']['symbol'], enum)
                self.assertEqual(getters['GetMap']['additional_return'], False)

        base_path = ROOT / CAPTURE / 'BattleBaseStageTemplate.lua.traces.json'
        base_trace = json.loads(base_path.read_text(encoding='utf-8'))
        cost_fnew, cost_tsets, cost_body = trace_method_binding(base_trace, 59, 'GetCost')
        self.assertEqual((cost_fnew['pc'], cost_tsets['pc']), (49, 50))
        self.assertEqual(cost_fnew['a'], cost_tsets['a'])
        self.assertEqual(cost_fnew['a'], 1)
        self.assertEqual(cost_fnew['child_prototype_index'], 23)
        self.assertEqual(cost_body[0]['opcode'], 'KSHORT')
        self.assertEqual(cost_body[0]['a'], 1)
        self.assertEqual(cost_body[0]['d'], 0)
        self.assertEqual(cost_body[1]['opcode'], 'RET1')
        self.assertEqual(cost_body[1]['a'], 1)
        attribute_fnew, attribute_tsets, attribute_body = trace_method_binding(
            base_trace, 59, 'GetAttributeFactor')
        self.assertEqual((attribute_fnew['pc'], attribute_tsets['pc']), (51, 52))
        self.assertEqual(attribute_fnew['a'], attribute_tsets['a'])
        self.assertEqual(attribute_fnew['a'], 1)
        self.assertEqual(attribute_fnew['child_prototype_index'], 24)
        self.assertIn('attribute_factor', [row.get('literal') for row in attribute_body])
        self.assertIn('Vector3', [row.get('literal') for row in attribute_body])
        base_methods = catalog['template_method_bindings']['BattleBaseStageTemplate']
        self.assertEqual(base_methods['source_trace'],
                         base_path.relative_to(ROOT).as_posix())
        self.assertEqual(base_methods['methods']['GetCost']['parent_prototype'], 59)
        self.assertEqual(base_methods['methods']['GetAttributeFactor']['parent_prototype'], 59)

        cost = catalog['cost_evidence']
        self.assertEqual(cost['status'],
                         'native-cost-field-absent-template-getter-zero-recorded-separately')
        self.assertFalse(cost['native_stage_field_present'])
        self.assertIsNone(cost['native_stage_cost'])
        self.assertEqual(cost['template_getter']['value'], 0)
        self.assertEqual(cost['template_getter']['binding']['child_prototype'], 23)
        self.assertEqual(cost['separate_attribute_factor_getter']['binding']['child_prototype'], 24)
        self.assertTrue(cost['separate_attribute_factor_getter']['not_GetCost'])
        self.assertTrue(all(data.get_stage(stage_id)['cost'] is None
                            and data.get_stage(stage_id)['template_getters']['GetCost']['value'] == 0
                            for stage_id in data.STAGE_IDS))

        factory = json.loads(
            (ROOT / CAPTURE / 'BattleStageFactory.lua.traces.json').read_text(encoding='utf-8'))
        instructions = factory[0]['instructions']
        self.assertEqual(instructions[129].get('literal'), 'STAGE_TYPE_BASE_TEACHING')
        self.assertEqual(instructions[132].get('literal'), 'BattleBaseTeachStageTemplate')
        self.assertEqual(instructions[135]['opcode'], 'CALL')
        self.assertEqual(instructions[140].get('literal'), 'STAGE_TYPE_HERO_TEACHING')
        self.assertEqual(instructions[143].get('literal'), 'BattleHeroTeachStageTemplate')
        self.assertEqual(instructions[146]['opcode'], 'CALL')

    def test_unknown_ids_are_strict_and_all_getters_return_detached_values(self):
        getters = (
            data.get_stage, data.get_npc, data.get_chapter, data.get_chapter_client,
            data.get_drop, data.get_trial_level, data.get_stage_id_for_hero)
        for getter in getters:
            for invalid in (True, '4031011', 4031011.0, None):
                with self.subTest(getter=getter.__name__, invalid=invalid):
                    with self.assertRaises(TypeError):
                        getter(invalid)
        for getter in getters:
            self.assertIsNone(getter(0))
            self.assertIsNone(getter(9999999))
        for invalid_slot in (True, '1', 1.0, None):
            with self.assertRaises(TypeError):
                data.get_stage_player(4031011, invalid_slot)
        self.assertIsNone(data.get_stage_player(4031011, 0))
        self.assertIsNone(data.get_stage_player(0, 1))
        self.assertIsNone(data.get_stage_npcs(0))

        stage = data.get_stage(4031011)
        stage['native']['hero_list'][0][0] = 0
        stage['drop']['base_drop'][0][1] = 0
        stage['rewards'][0][1] = 0
        self.assertEqual(data.get_stage(4031011)['native']['hero_list'][0][0], 1011)
        self.assertGreater(data.get_stage(4031011)['drop']['base_drop'][0][1], 0)
        self.assertGreater(data.get_stage(4031011)['rewards'][0][1], 0)

        npc = data.get_npc(117001)
        npc['standard_system']['skill_lv'] = 0
        npc['active_skills'][0]['abilities'].append(0)
        self.assertEqual(data.get_npc(117001)['standard_system']['skill_lv'], 25)
        self.assertNotIn(0, data.get_npc(117001)['active_skills'][0]['abilities'])

        chapter = data.get_chapter(402)
        chapter['section_id_list'].clear()
        level = data.get_trial_level(60)
        level['hero_exp'] = 0
        pins = data.get_source_pins()
        pins.clear()
        catalog = data.get_catalog()
        catalog['stages'].clear()
        self.assertEqual(len(data.get_chapter(402)['section_id_list']), 11)
        self.assertEqual(data.get_trial_level(60)['hero_exp'], 206610)
        self.assertEqual(len(data.get_source_pins()), 88)
        self.assertEqual(len(data.get_catalog()['stages']), 96)

        json.dumps(data.get_catalog(), ensure_ascii=True, allow_nan=False)


if __name__ == '__main__':
    unittest.main()
