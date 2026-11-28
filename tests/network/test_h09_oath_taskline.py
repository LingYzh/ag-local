"""Exercise both oath phases for every configured hero, from facts to claimed rights."""
from unittest import TestCase

from v5_server.business import h07_favor_gifts, h08_oath_story_read_rules as rules
from v5_server.business import h08_oath_story_reads as oath


class OathTasklineTests(TestCase):
    def test_all_configured_tasklines_advance_from_events_and_saved_facts(self):
        for hero, config in rules.OATH_HEROES.items():
            with self.subTest(hero=hero):
                self.exercise_taskline(hero, config)

    def test_incomplete_legacy_task_list_restores_the_current_phase_from_owned_facts(self):
        hero = 1095
        row = oath._blank_hero(hero)
        row.update(oath=True, oath_level=1, oath_time=1800000000)
        own = {
            'hero_info_list': [{'hero_base_info': {'id': hero}, 'unlock': 1, 'clear_times': 30}],
            'archives': [{'archive_id': hero, 'video_list': [210950104]}],
        }
        values = {
            14501: {'hero_oath': [row]},
            14503: {'assignment_list': [
                {'id': 109501, 'progress': 2, 'complete_flag': 0, 'expired_timestamp': 0},
                {'id': 109503, 'progress': 1, 'complete_flag': 1, 'expired_timestamp': 0}],
                'send_type': 0},
            14009: own, 58001: {'dorm': [{'id': 6, 'archives_id': [hero]}]},
        }
        _, assignments = oath.oath_initialization(values)
        restored = {r['id']: (r['progress'], r['complete_flag']) for r in assignments['assignment_list']}
        self.assertEqual(restored, {109501: (2, 0), 109502: (1, 0), 109503: (1, 1), 109504: (1, 0)})
        self.assertEqual(oath.oath_initialization(values | {14503: assignments})[1], assignments)

    def test_black_zone_result_keeps_legacy_intents_and_checks_optional_team(self):
        from v5_server.business import h08_weekly_mode_rules as weekly
        old = weekly.make_black_zone_complete_transaction(weekly.initial_black_zone_selection(),
                                                          1, 30, 1800000000)
        weekly.validate_intent(old)
        for heroes, valid in (([1095], True), ([1049, 1284], True), ([1095, 1095], False),
                              ([True], False), ([], False)):
            with self.subTest(heroes=heroes):
                with_team = dict(old, request={**old['request'], 'oath_hero_ids': heroes})
                if valid:
                    weekly.validate_intent(with_team)
                else:
                    with self.assertRaises(ValueError):
                        weekly.validate_intent(with_team)

    def exercise_taskline(self, hero, config):
        archive = oath._archive_for_hero(hero)
        own = {
            'hero_info_list': [{'hero_base_info': {'id': hero}, 'unlock': 1,
                                'trust': {'level': 5}, 'clear_times': 30}],
            'archives': [{'archive_id': archive, 'video_list': [config['story_id']],
                          'exp': h07_favor_gifts.MAX_FAVOR_EXP}],
        }
        ring = config['ring_id']
        values = {
            14009: own, 17009: {'material_list': [{'id': ring, 'num': 1}]},
            32009: {'poster_girl': hero, 'icon_frame_list': [], 'tag_info_list': [],
                    'chat_bubble_list': []},
            24009: {'user_chapter_list': [{'id': config['stage_id'], 'clear_times': 1}]},
            58001: {'dorm': [{'id': 6, 'archives_id': [archive]}]},
        }
        projector = oath.Projector(values)
        balances, sources = {ring: 1}, {ring: 17009}
        now = 1800000000

        def apply(command, request):
            tx = oath.make_business_transaction(command, request, now)
            rewards = projector.apply(tx, own, values, balances, sources)
            projector.render_into(values)
            return rewards

        def event(kind, **fields):
            oath.observe_accepted_event(projector, {'kind': kind, **fields}, own, values)

        first, second = (list(range(hero * 100 + n, hero * 100 + n + 4)) for n in (1, 5))
        apply(14514, {'hero_id': hero})
        self.assertEqual(balances[ring], 0)
        with self.assertRaisesRegex(ValueError, 'task-incomplete'):
            apply(14512, {'id': first})
        for _ in range(3):
            event('hall_interaction', target_id=1, request={'hero_id': hero})
        earned = apply(14512, {'id': first})
        self.assertEqual(projector.private_response_dto()['state']['heroes'][hero]['oath_level'], 2)
        self.assertEqual(apply(14512, {'id': first}), [])
        for kind in ('weekly_normal_complete', 'weekly_dream_normal_complete', 'weekly_boss_complete',
                     'weekly_black_zone_complete', 'weekly_black_zone_stage_complete'):
            event(kind, request={'outcome': 3, 'oath_hero_ids': [hero]})
            event(kind, request={'outcome': 1, 'hero_ids': [hero]})  # A pre-upgrade win.
            event(kind, request={'outcome': 1, 'oath_hero_ids': [hero]})
        self.assertEqual(projector.private_response_dto()['state']['tasks'][second[0]]['progress'], 5)
        for _ in range(15):
            event('resource_battle', request={'hero_ids': [hero], 'battle_times': 1})
        event('dorm_gift', request={'hero_id': hero, 'furniture': [{'id': 951001, 'num': 1}]})
        for day in ('2026-11-28', '2026-11-28', '2026-11-29'):
            oath.observe_assistant_day(projector, hero, day, own, values)
        earned += apply(14512, {'id': second})
        dto = projector.private_response_dto()
        self.assertEqual(dto['state']['heroes'][hero]['oath_level'], 3)
        self.assertEqual({r['id']: (r['progress'], r['complete_flag']) for r in dto['assignments']['assignment_list']},
                         {i: (rules.OATH_TASKS[i]['need'], 1) for i in first + second})
        self.assertEqual(sorted((r['id'], r['num']) for r in earned),
                         sorted((item, 1) for _, _, item in rules.OATH_RIGHTS[hero]))
        self.assertEqual(apply(14512, {'id': second}), [])
