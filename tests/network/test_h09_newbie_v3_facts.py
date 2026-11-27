from copy import deepcopy
import json
import unittest

from v5_server.business import h07_character_growth as growth
from v5_server.business import h07_character_growth_rules as growth_rules
from v5_server.business import h07_archive_texts as archive_texts
from v5_server.business import h07_astrolabe_rules as astrolabe_rules
from v5_server.business import h07_equipment_enchant as enchant
from v5_server.business import h07_equipment_enchant_rules as enchant_rules
from v5_server.business import h07_equipment_rules as equip_rules
from v5_server.business import h07_task_rewards as task_rewards
from v5_server.business import h08_hero_trial as hero_trial
from v5_server.business import h08_transition as transition
from v5_server.business import h08_transition_rules as transition_rules
from v5_server.business import h08_item_grants as grants
from v5_server.business import h09_newbie_v3_facts as facts
from v5_server.business import h09_newbie_v3_tasks as tasks
from v5_server.business import h09_teaching_owner as teaching_owner
from v5_server.business import h09_teaching_progress as teaching_progress
from tests.network.test_h07_equipment_enchant import _fixture as enchant_fixture
from tests.network.test_h07_equipment_enchant import _gear as enchant_gear
from tests.network.test_h07_equipment_enchant import _tx as enchant_tx


class ModernStockFactsTests(unittest.TestCase):
    def test_teaching_facts_cover_only_registered_modern_rows(self):
        self.assertEqual(len(facts._STOCK_ROWS), 164)
        self.assertEqual(len({row[2] for row in facts._STOCK_ROWS}), 17)
        self.assertEqual({
            condition: sum(row[2] == condition for row in facts._STOCK_ROWS)
            for condition in (109, 213, 215, 216)
        }, {109: 1, 213: 9, 215: 9, 216: 6})

        providers = teaching_progress.fresh_providers()
        result = facts.stock_lower_bounds(providers, None)
        self.assertEqual(set(result), {160160, 160173, 160225})
        self.assertEqual((result[160160], result[160173], result[160225]), (0, 0, 0))

        self.assertEqual(self.task_id(406, (0,), 2), 160160)
        self.assertEqual(self.task_id(406, (0,), 6), 160225)
        self.assertEqual(self.task_id(405, (402,), 5), 160173)
        supported_405 = {
            ident for ident in result
            if tasks.native_task(ident)['condition'] == 405
        }
        self.assertEqual(supported_405, {160173})

    def test_teaching_orphan_and_wrong_hero_owner_do_not_add_stock_progress(self):
        orphan = teaching_progress.fresh_providers()
        orphan[47001]['base_stage_list'].append({'id': 6020304, 'clear_times': 99})
        orphan_result = facts.stock_lower_bounds(orphan, None)
        self.assertEqual(orphan_result[160173], 0)

        wrong_owner = teaching_progress.fresh_providers()
        hero_row = next(row for row in wrong_owner[47003]['hero_teaching_list']
                        if row['hero_id'] == 1084)
        hero_row['stage_list'].append({'id': 4031011, 'clear_times': 99})
        wrong_result = facts.stock_lower_bounds(wrong_owner, None)
        self.assertEqual(wrong_result[160160], 0)

        missing_base = teaching_progress.fresh_providers()
        missing_base.pop(47001)
        missing_hero = teaching_progress.fresh_providers()
        missing_hero.pop(47003)
        self.assertNotIn(160173, facts.stock_lower_bounds(missing_base, None))
        self.assertNotIn(160160, facts.stock_lower_bounds(missing_hero, None))
        self.assertEqual(facts.stock_lower_bounds({}, None), {})

    def test_late_modern_stock_uses_current_teaching_owner_over_zero_seed(self):
        current = teaching_progress.fresh_providers()
        for row in current[47001]['base_stage_list']:
            row['clear_times'] = 1
        for hero_row in current[47003]['hero_teaching_list']:
            for row in hero_row['stage_list']:
                row['clear_times'] = 1

        owner = hero_trial.Projector(deepcopy(current))
        teaching_owner.bootstrap(owner, current)
        self.assertEqual(owner._provider, current[47003])
        self.assertEqual(owner._base_provider, current[47001])

        task = task_rewards.TaskProjector({})
        task._growth_values = teaching_progress.fresh_providers()
        task._gear_projectors[47003] = owner
        seeded = facts.stock_lower_bounds(task._growth_values, None)
        self.assertEqual((seeded[160160], seeded[160173], seeded[160225]), (0, 0, 0))

        current_values = task._modern_newbie_stock_values()
        current_facts = facts.stock_lower_bounds(current_values, None)
        self.assertEqual((current_facts[160160], current_facts[160173],
                          current_facts[160225]), (2, 5, 6))

    def test_warchess_counts_only_distinct_validated_hundred_percent_chapters(self):
        from v5_server.business import h09_warchess as chess
        provider = chess.fresh_provider()
        rows = [row for group in provider['chess_map_list'] for row in group['chapter_info']]
        selected = []
        for row in rows:
            config = chess.CFG['levels'][str(row['chapter_id'])]
            if (config['sbox_num'] * config['sbox_progress'] +
                    config['lbox_num'] * config['lbox_progress']) >= 100:
                selected.append(row)
        self.assertGreaterEqual(len(selected), 3)
        ident = self.task_id(463, (0,), 3)
        zero = facts.stock_lower_bounds({49001: provider}, None)
        self.assertEqual(zero[ident], 0)
        # Merely selecting/unlocking a chapter is not completion.
        provider['chess_map_list'][0]['chapter'] = rows[0]['chapter_id']
        self.assertEqual(facts.stock_lower_bounds({49001: provider}, None)[ident], 0)
        for row in selected[:3]:
            config = chess.CFG['levels'][str(row['chapter_id'])]
            row['box'] = [{'id': 10203, 'num': config['sbox_num']},
                          {'id': 10204, 'num': config['lbox_num']}]
        before = deepcopy(provider)
        result = facts.stock_lower_bounds({49001: provider}, None)
        self.assertEqual(result[ident], 3)
        for task_id, rule in tasks.TASK_RULES.items():
            if tasks.native_task(task_id)['condition'] == 463:
                self.assertEqual(result[task_id], min(rule[1], 3))
        self.assertEqual(provider, before)
        restored = json.loads(json.dumps(provider))
        self.assertEqual(facts.stock_lower_bounds({49001: restored}, None), result)
        for change in ('duplicate', 'bool', 'over_capacity'):
            broken = deepcopy(provider)
            target = broken['chess_map_list'][0]['chapter_info'][0]
            if change == 'duplicate':
                broken['chess_map_list'][0]['chapter_info'].append(deepcopy(target))
            else:
                config = chess.CFG['levels'][str(target['chapter_id'])]
                target['box'] = [{'id': 10203, 'num': True if change == 'bool'
                                  else config['sbox_num'] + 1}]
            with self.assertRaises(ValueError):
                facts.stock_lower_bounds({49001: broken}, None)

    def hero(self, ident=1084, *, level=20, unlocked=1):
        row = grants._locked_hero_row(ident)
        row['unlock'] = unlocked
        base = row['hero_base_info']
        base['level'] = level
        base['exp'] = growth_rules.HERO_LEVEL_EXP_SUM[level - 1]
        return row

    def task_id(self, condition, param, need):
        for ident, rule in tasks.TASK_RULES.items():
            row = tasks.native_task(ident)
            row_param = tuple(row['additional_parameter']) if type(row['additional_parameter']) is list else ()
            if row['condition'] == condition and row_param == param and rule[1] == need:
                return ident
        self.fail(f'missing task condition={condition}, param={param}, need={need}')

    def transition_hero(self, ident, *, unlocked=1):
        hero = self.hero(ident, unlocked=unlocked)
        hero['hero_base_info']['exclusive_skill_list'] = [
            {'slot_id': slot_id, 'skill_list': [], 'talent_points': 2}
            for slot_id in sorted(transition_rules.HERO_SLOT_SKILLS[ident])
        ]
        return hero

    def save_full_transition_skills(self, own):
        for hero in own['hero_info_list']:
            ident = hero['hero_base_info']['id']
            if not hero['unlock']:
                continue
            for slot_id, allowed in sorted(transition_rules.HERO_SLOT_SKILLS[ident].items()):
                skill_list = [
                    {'skill_id': skill_id, 'skill_level': 1}
                    for skill_id in sorted(allowed)[:2]
                ]
                transaction = transition.make_transaction(14114, {
                    'hero_id': ident, 'slot_id': slot_id, 'skill_list': skill_list,
                }, 1790000000 + ident + slot_id)
                self.assertIsNotNone(transaction)
                _projected, own, _costs, _refunds = transition.Projector({}).preview_for_tasks(
                    transaction, own, {},
                )
        return own

    def test_actual_stock_columns_and_no_locked_or_transition_skill_inflation(self):
        hero = self.hero()
        base = hero['hero_base_info']
        for skill in base['skill']:
            skill['skill_level'] = 5
        base['exclusive_skill_list'] = [
            {
                'slot_id': slot_id,
                'talent_points': 2,
                'skill_list': [
                    {'skill_id': skill_id, 'skill_level': 1}
                    for skill_id in sorted(transition_rules.HERO_SLOT_SKILLS[1084][slot_id])[:2]
                ],
            }
            for slot_id in sorted(transition_rules.HERO_SLOT_SKILLS[1084])
        ]
        base['skill_intensify_attribute_list'] = [{'attribute_id': 1, 'value': 999}]
        base['weapon']['exp'] = growth_rules.WEAPON_LEVEL_EXP_SUM[19]
        values = {14009: {'hero_info_list': [hero, self.hero(1039, level=80, unlocked=0)]}}
        before = deepcopy(values)
        result = facts.stock_lower_bounds(values, 15)
        self.assertEqual(result[160135], 15)
        self.assertEqual(result[160136], 1)
        self.assertEqual(result[160149], 1)  # needs three heroes, only one is owned
        self.assertEqual(result[160137], 1)
        self.assertEqual(result[160150], 1)  # 6 ordinary skills sum to30
        self.assertEqual(result[160176], 0)  # excludes transition/intensify additions
        self.assertEqual(result[160138], 1)
        self.assertEqual(values, before)
        loaded = {int(command): provider for command, provider in json.loads(json.dumps(values)).items()}
        self.assertEqual(result, facts.stock_lower_bounds(loaded, 15))

    def test_exact_stage_membership_does_not_infer_neighboring_stage_or_sweep(self):
        values = {24009: {'user_chapter_list': [
            {'id': 1030107, 'clear_times': 1, 'star_list': [1, 1, 1]},
            {'id': 1030206, 'clear_times': 0, 'star_list': []}]},
                  15009: {'currency_list': [{'id': 2, 'num': 999999}]}}
        result = facts.stock_lower_bounds(values, None)
        self.assertEqual(result[160139], 1)
        self.assertEqual(result[160140], 0)
        for ident, rule in tasks.TASK_RULES.items():
            if tasks.native_task(ident)['condition'] in (301, 350, 481, 500, 700):
                self.assertNotIn(ident, result)

    def test_equipment_uses_original_exp_level_and_ignores_unknown_imported_prefab(self):
        prefab = next(i for i, row in equip_rules.PREFABS.items()
                      if row['star'] == 5 and row['max_level'] == (10, 20, 30, 40, 50, 60))
        row = {'equip_id': 10, 'prefab_id': prefab, 'exp': equip_rules.EXP_THRESHOLDS[5][9],
               'now_break_level': 0, 'hero_id': 0}
        unknown = {'equip_id': 11, 'prefab_id': 999999, 'exp': 0,
                   'now_break_level': 0, 'hero_id': 0}
        result = facts.stock_lower_bounds({13009: {'equip_list': [row, unknown]}}, None)
        self.assertEqual(result[160165], 1)
        self.assertEqual(result[160178], 0)
        row['exp'] += 1
        with self.assertRaises(ValueError):
            facts.stock_lower_bounds({13009: {'equip_list': [row]}}, None)

    def test_archive_favor_uses_shared_archive_exp_and_deduplicates_forms(self):
        task_id = self.task_id(109, (0, 3), 1)
        hero = self.hero(1084)
        hero['trust'] = {'level': 5}
        own = {
            'hero_info_list': [hero],
            'archives': [{'archive_id': 1084, 'exp': 299, 'text_list': []}],
        }
        before = deepcopy(own)
        result = facts.stock_lower_bounds({14009: own}, None)
        self.assertEqual(result[task_id], 0)
        self.assertEqual(own, before)

        own['archives'][0]['exp'] = archive_texts.MINIMUM_EXP[2]
        at_threshold = deepcopy(own)
        result = facts.stock_lower_bounds({14009: own}, None)
        self.assertEqual(result[task_id], 1)
        self.assertEqual(own, at_threshold)
        cold = {int(command): value for command, value in json.loads(json.dumps({14009: own})).items()}
        self.assertEqual(result, facts.stock_lower_bounds(cold, None))

        form_ids = archive_texts.ARCHIVE_HERO_IDS[1084]
        self.assertEqual(set(form_ids), {1084, 1184, 1284})
        self.assertEqual(facts._owned_archive_ids(form_ids), {1084})
        multiple_forms = [deepcopy(hero) for _ in form_ids]
        for form, form_id in zip(multiple_forms, form_ids):
            form['hero_base_info']['id'] = form_id
            form['hero_base_info']['exclusive_skill_list'] = []
        multi_own = {
            'hero_info_list': multiple_forms,
            'archives': [{'archive_id': 1084, 'exp': 300, 'text_list': []}],
        }
        self.assertEqual(facts.stock_lower_bounds({14009: multi_own}, None)[task_id], 1)

    def test_archive_favor_requires_owned_form_and_complete_archive_provider(self):
        task_id = self.task_id(109, (0, 3), 1)
        unowned = self.hero(1012)
        provider = {
            'hero_info_list': [unowned],
            'archives': [{'archive_id': 1084, 'exp': 1000, 'text_list': []}],
        }
        self.assertEqual(facts.stock_lower_bounds({14009: provider}, None)[task_id], 0)
        self.assertNotIn(task_id, facts.stock_lower_bounds({}, None))
        self.assertNotIn(task_id, facts.stock_lower_bounds({14009: {
            'hero_info_list': [self.hero(1084)],
        }}, None))
        self.assertNotIn(task_id, facts.stock_lower_bounds({14009: {
            'archives': [{'archive_id': 1084, 'exp': 1000}],
        }}, None))

    def test_archive_favor_rejects_bool_exp_and_duplicate_archive_rows(self):
        task_id = self.task_id(109, (0, 3), 1)
        hero = self.hero(1084)
        invalid_providers = (
            {'hero_info_list': [hero], 'archives': [
                {'archive_id': 1084, 'exp': True},
            ]},
            {'hero_info_list': [hero], 'archives': [
                {'archive_id': 1084, 'exp': 300},
                {'archive_id': 1084, 'exp': 600},
            ]},
        )
        for provider in invalid_providers:
            before = deepcopy(provider)
            with self.assertRaises(ValueError):
                facts.stock_lower_bounds({14009: provider}, None)
            self.assertEqual(provider, before)

    def test_rebuild_stock_distinguishes_ordinary_race_from_hero_rebuild(self):
        values, own, _balances, _sources = enchant_fixture()
        ordinary_before = deepcopy(values)
        ordinary_preview, _own, _costs, _refunds = enchant.Projector(values).preview(
            enchant_tx(13032, {'equip_id': 7001}), own, values,
        )
        ordinary_confirmed, _own, _costs, _refunds = ordinary_preview.preview(
            enchant_tx(13034, {'equip_id': 7001, 'confirm': True}), own, values,
        )
        ordinary_provider = deepcopy(values[13009])
        ordinary_provider['equip_list'] = ordinary_confirmed._provider['equip_list']
        ordinary_provider['equip_list'].append({
            'equip_id': 7002, 'prefab_id': 999999, 'exp': 0,
            'now_break_level': 0, 'hero_id': 0, 'race': 1284,
        })
        ordinary_result = facts.stock_lower_bounds({13009: ordinary_provider}, None)
        rebuild_task = self.task_id(213, (), 1)
        self.assertEqual(ordinary_result[rebuild_task], 0)
        self.assertEqual(values, ordinary_before)

        hero_id = 1284
        self.assertIn(hero_id, enchant_rules.HERO_RACES)
        rebuild_values = deepcopy(values)
        rebuild_own = deepcopy(own)
        rebuild_own['hero_info_list'].append({
            'hero_base_info': {'id': hero_id}, 'unlock': 1, 'equip': [],
        })
        enchant_gear(rebuild_values)['race'] = enchant_rules.HERO_RACES[hero_id]
        projected, _own, _costs, _refunds = enchant.Projector(rebuild_values).preview(
            enchant_tx(13046, {'equip_id': 7001, 'hero_id': hero_id}),
            rebuild_own, rebuild_values,
        )
        provider = deepcopy(rebuild_values[13009])
        provider['equip_list'] = projected._provider['equip_list']
        provider['equip_list'].append({
            'equip_id': 7002, 'prefab_id': 999999, 'exp': 0,
            'now_break_level': 0, 'hero_id': 0, 'race': hero_id,
        })
        provider_before = deepcopy(provider)
        rebuilt = facts.stock_lower_bounds({13009: provider}, None)
        self.assertEqual(rebuilt[rebuild_task], 1)
        self.assertEqual(rebuild_values[13009]['equip_list'][0]['race'], enchant_rules.HERO_RACES[hero_id])
        self.assertEqual(provider, provider_before)
        cold = {int(command): value for command, value in json.loads(json.dumps({13009: provider})).items()}
        self.assertEqual(rebuilt, facts.stock_lower_bounds(cold, None))

    def test_transition_stock_uses_validated_current_skill_entries_and_unlocked_heroes(self):
        one_hero = self.transition_hero(1001)
        locked = self.transition_hero(1012, unlocked=0)
        for slot_id, allowed in transition_rules.HERO_SLOT_SKILLS[1012].items():
            locked['hero_base_info']['exclusive_skill_list'][slot_id - 1]['skill_list'] = [
                {'skill_id': skill_id, 'skill_level': 1}
                for skill_id in sorted(allowed)[:2]
            ]
        own = self.save_full_transition_skills({'hero_info_list': [one_hero, locked]})
        before = deepcopy(own)
        full = facts.stock_lower_bounds({14009: own}, None)
        one_hero_12 = self.task_id(215, (12,), 1)
        three_heroes_12 = self.task_id(215, (12,), 3)
        self.assertEqual(full[one_hero_12], 1)
        self.assertEqual(full[three_heroes_12], 1)
        self.assertEqual(own, before)

        empty_tx = transition.make_transaction(14114, {
            'hero_id': 1001, 'slot_id': 1, 'skill_list': [],
        }, 1790001001)
        _projected, empty_own, _costs, _refunds = transition.Projector({}).preview_for_tasks(
            empty_tx, own, {},
        )
        empty = facts.stock_lower_bounds({14009: empty_own}, None)
        self.assertEqual(empty[one_hero_12], 0)
        self.assertEqual(empty[self.task_id(215, (1,), 1)], 1)

        alternatives = sorted(transition_rules.HERO_SLOT_SKILLS[1001][1])[2:4]
        replacement_tx = transition.make_transaction(14114, {
            'hero_id': 1001, 'slot_id': 1,
            'skill_list': [{'skill_id': skill_id, 'skill_level': 1} for skill_id in alternatives],
        }, 1790001002)
        _projected, replaced_own, _costs, _refunds = transition.Projector({}).preview_for_tasks(
            replacement_tx, empty_own, {},
        )
        replaced = facts.stock_lower_bounds({14009: replaced_own}, None)
        self.assertEqual(replaced[one_hero_12], 1)

        three = {'hero_info_list': [self.transition_hero(i) for i in (1001, 1012, 1013)]}
        three = self.save_full_transition_skills(three)
        multi = facts.stock_lower_bounds({14009: three}, None)
        self.assertEqual(multi[three_heroes_12], 3)
        cold = {int(command): value for command, value in json.loads(json.dumps({14009: three})).items()}
        self.assertEqual(multi, facts.stock_lower_bounds(cold, None))

    def test_astrolabe_stock_requires_configured_complete_positional_lines(self):
        hero_id = 1001
        groups = astrolabe_rules.HEROES[hero_id][4]

        def line(group):
            return {
                node[2]: node_id
                for node_id, node in astrolabe_rules.NODES.items()
                if hero_id in node[0] and node[1] == group
            }

        first = line(groups[0])
        second = line(groups[1])
        third = line(groups[2])
        full_hero = self.hero(hero_id)
        full_hero['hero_base_info']['unlock_astrolabe'] = (
            [first[1], first[2]] + [second[1], second[2], second[3]]
            + [third[1], third[2], third[3]]
        )
        full_hero['hero_base_info']['using_astrolabe'] = [first[3]]
        full = facts.stock_lower_bounds({14009: {'hero_info_list': [full_hero]}}, None)
        three_lines = self.task_id(216, (3,), 1)
        self.assertEqual(full[three_lines], 1)
        self.assertEqual(full[self.task_id(216, (1,), 1)], 1)

        broken = self.hero(hero_id)
        broken['hero_base_info']['unlock_astrolabe'] = [first[1], first[2], second[3]]
        broken_result = facts.stock_lower_bounds({14009: {'hero_info_list': [broken]}}, None)
        self.assertEqual(broken_result[self.task_id(216, (1,), 1)], 0)

        three_heroes = []
        for ident in (1001, 1012, 1013):
            allowed_groups = astrolabe_rules.HEROES[ident][4]
            group = allowed_groups[0]
            nodes = {
                node[2]: node_id
                for node_id, node in astrolabe_rules.NODES.items()
                if ident in node[0] and node[1] == group
            }
            hero = self.hero(ident)
            hero['hero_base_info']['unlock_astrolabe'] = [nodes[pos] for pos in (1, 2, 3)]
            three_heroes.append(hero)
        before = deepcopy(three_heroes)
        multi = facts.stock_lower_bounds({14009: {'hero_info_list': three_heroes}}, None)
        self.assertEqual(multi[self.task_id(216, (1,), 3)], 3)
        self.assertEqual(three_heroes, before)
        cold_values = {'14009': {'hero_info_list': three_heroes}}
        cold = {int(command): value for command, value in json.loads(json.dumps(cold_values)).items()}
        self.assertEqual(multi, facts.stock_lower_bounds(cold, None))

    def test_no_providers_no_facts_and_strict_invalid_identities(self):
        self.assertEqual(facts.stock_lower_bounds({}, None), {})
        self.assertEqual(len(facts._STOCK_ROWS), 164)
        self.assertEqual({
            condition: sum(row[2] == condition for row in facts._STOCK_ROWS)
            for condition in (109, 213, 215, 216)
        }, {109: 1, 213: 9, 215: 9, 216: 6})
        only_equipment = facts.stock_lower_bounds({13009: {'equip_list': []}}, None)
        self.assertIn(self.task_id(213, (), 1), only_equipment)
        self.assertNotIn(self.task_id(109, (0, 3), 1), only_equipment)
        self.assertNotIn(self.task_id(215, (1,), 1), only_equipment)
        self.assertNotIn(self.task_id(216, (1,), 1), only_equipment)
        only_heroes = facts.stock_lower_bounds({14009: {'hero_info_list': []}}, None)
        self.assertNotIn(self.task_id(213, (), 1), only_heroes)
        hero = self.hero()
        for values, level in (({14009: {'hero_info_list': [hero, hero]}}, 1),
                              ({14009: {'hero_info_list': [dict(hero, unlock=True)]}}, 1),
                              ({}, True),
                              ({24009: {'user_chapter_list': [{'id': 1030107, 'clear_times': True}]}}, 1)):
            before = deepcopy(values)
            with self.assertRaises(ValueError):
                facts.stock_lower_bounds(values, level)
            self.assertEqual(values, before)

    def test_actual_growth_shadow_takes_precedence_over_seed_ownership(self):
        seed_own = {'hero_info_list': [self.hero(level=1)]}
        actual = deepcopy(seed_own)
        actual['hero_info_list'][0]['hero_base_info']['level'] = 20
        actual['hero_info_list'][0]['hero_base_info']['exp'] = growth_rules.HERO_LEVEL_EXP_SUM[19]
        self.assertEqual(facts.stock_lower_bounds({14009: seed_own}, 20)[160136], 0)
        self.assertEqual(facts.stock_lower_bounds({14009: seed_own}, 20, own=actual)[160136], 1)


if __name__ == '__main__':
    unittest.main()
