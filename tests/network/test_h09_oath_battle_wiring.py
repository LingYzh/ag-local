"""Business wiring checks for oath battle tasks and accepted Core wins."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from v5_server.business import h08_chapter19_map, h08_oath_story_read_rules as oath_rules
from v5_server.business import h08_oath_story_reads as oath
from v5_server.business import h08_prologue_rules, h08_story_replay, h08_story_rules
from v5_server.business import h09_core_challenge_projector, h09_core_normal_projector
from v5_server.business.h07_role_transactions import (
    proficiency_transaction, validate_proficiency_pair,
)
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec
from tests.network.test_h08_prologue_rpc import _PrologueRpcHarness, _SCHEMA_PATH


_NOW = 1_800_000_000


def _owned(hero_id):
    return {
        'hero_info_list': [{
            'hero_base_info': {'id': hero_id}, 'unlock': 1,
            'trust': {'level': 5}, 'clear_times': 0,
        }],
        'archives': [],
    }


def _oath_projector(hero_id):
    own = _owned(hero_id)
    ring = oath_rules.OATH_HEROES[hero_id]['ring_id']
    values = {
        14009: own,
        17009: {'material_list': [{'id': ring, 'num': 1}]},
        24009: {'user_chapter_list': []},
        12009: {'user_level': 80},
        32009: {'poster_girl': hero_id, 'icon_frame_list': [],
                'tag_info_list': [], 'chat_bubble_list': []},
    }
    projector = oath.Projector(values)
    balances, sources = {ring: 1}, {ring: 17009}
    create = oath.make_business_transaction(14514, {'hero_id': hero_id}, _NOW)
    projector.apply(create, own, values, balances, sources)
    projector._oath_state['heroes'][hero_id]['oath_level'] = 2
    oath._sync_tasks(projector._oath_state, hero_id, own, values)
    return projector, own, values, balances, sources


class OathBattleWiringTests(TestCase):
    def test_each_configured_stage_is_a_reachable_mainline_win_route(self):
        for hero, config in oath_rules.OATH_HEROES.items():
            stage_id = config['stage_id']
            with self.subTest(hero=hero, stage=stage_id):
                self.assertIn(stage_id, h08_story_rules.MAINLINE_STAGES)
                self.assertIn(stage_id, h08_prologue_rules.STAGES)
                task = hero * 100 + 8
                self.assertEqual(oath_rules.OATH_TASKS[task]['condition'], 401)
                self.assertEqual(oath_rules.OATH_TASKS[task]['parameter'], stage_id)

                stage = h08_story_rules.MAINLINE_STAGES[stage_id]
                prerequisites = set(stage['prerequisites']) | set(
                    h08_story_rules.MAINLINE_CHAPTER_PREREQUISITES.get(stage_id, ()))
                rows = [{'id': ident, 'clear_times': 1, 'star_list': [1, 1, 1]}
                        for ident in sorted(prerequisites)]
                values = {12009: {'user_level': 80},
                          14009: _owned(hero),
                          24009: {'user_chapter_list': rows}}
                self.assertIn(stage_id, h08_story_replay.allowed_targets(values)['chapter_mainline_clear'])
                self.assertTrue(h08_story_replay.can_enter_battle(values, stage_id))
                transaction = h08_story_replay.make_mainline_transaction(
                    values, stage_id, 41, 1, 1_000, 0, _NOW,
                    hero_ids=(), resurrect_times=0,
                    hit_count=0 if stage_id in h08_story_replay.HIT_COUNT_STAGES else None,
                )
                self.assertIsNotNone(transaction)
                self.assertEqual(transaction['kind'], 'chapter_mainline_clear')
                self.assertIsNone(h08_story_replay.make_mainline_transaction(
                    values, stage_id, 42, 0, 1_000, 0, _NOW,
                    hero_ids=(), resurrect_times=0,
                    hit_count=0 if stage_id in h08_story_replay.HIT_COUNT_STAGES else None,
                ))

                if stage_id in h08_chapter19_map.TRIAL_STAGES:
                    self.assertEqual(h08_prologue_rules.STAGES[stage_id]['team_type'], -1)
                    self.assertNotIn(stage_id, h08_prologue_rules.CHAPTER_MAINLINE_OWNED_STAGES)
                    self.assertTrue(h08_prologue_rules.STAGES[stage_id]['standard_ids'])
                    locked = deepcopy(values)
                    locked[12009]['user_level'] = 59
                    self.assertFalse(h08_story_replay.can_enter_battle(locked, stage_id))

    def test_all_three_configured_stages_settle_through_the_production_rpc(self):
        codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        for hero, config in oath_rules.OATH_HEROES.items():
            stage_id = config['stage_id']
            with self.subTest(hero=hero, stage=stage_id), TemporaryDirectory() as directory:
                prerequisites = set(h08_story_rules.MAINLINE_STAGES[stage_id]['prerequisites']) | set(
                    h08_story_rules.MAINLINE_CHAPTER_PREREQUISITES.get(stage_id, ()))
                rows = [{'id': ident, 'clear_times': 1, 'star_list': [1, 1, 1]}
                        for ident in sorted(prerequisites)]
                harness = _PrologueRpcHarness(
                    Path(directory) / 'settings.json', codec,
                    total_exp=100_000, user_level=80, rows=rows,
                )
                try:
                    entered = harness.enter(stage_id)
                    ack = next(frame for frame in entered if frame.command == 54031)
                    self.assertEqual(codec.decode('p54_pb.sc_54031', ack.body)['result'], 0)
                    session = harness.plan._battle_sessions.current()
                    self.assertEqual(session.owned_hero_ids, ())
                    harness.attach_report(session, outcome=1, elapsed_ms=45_144,
                                          resurrect_times=0)
                    settled = harness.settle(session.battle_id)
                    reply = next(frame for frame in settled if frame.command == 54033)
                    result = codec.decode('p54_pb.sc_54033', reply.body)
                    self.assertEqual(result['result'], 0)
                    self.assertEqual(result['battle_result']['dest'], stage_id)

                    providers = {
                        item[0]: value for item, value in zip(
                            harness.plan._items,
                            harness.plan._provider_values(harness.plan._now()), strict=True,
                        )
                    }
                    cleared = next(row for row in providers[24009]['user_chapter_list']
                                   if row['id'] == stage_id)
                    self.assertGreater(cleared['clear_times'], 0)
                    txs = list(harness.plan._settings_store.snapshot()['role_transactions'])
                    battle = next(tx for tx in reversed(txs)
                                  if tx['kind'] == 'chapter_mainline_clear'
                                  and tx['target_id'] == stage_id)
                    self.assertEqual(battle['request']['outcome'], 1)
                    self.assertEqual(battle['request']['hero_ids'], [])
                    self.assertFalse(any(tx['kind'] == 'hero_proficiency'
                                         and tx['request']['battle_kind'] == 'chapter_mainline_clear'
                                         for tx in txs[-3:]))
                finally:
                    harness.plan._settings_store.close()

    def test_mainline_stage_event_advances_and_claims_the_configured_401_task(self):
        hero = 1095
        projector, own, values, balances, sources = _oath_projector(hero)
        stage_id = oath_rules.OATH_HEROES[hero]['stage_id']
        tx = h08_story_replay.make_mainline_transaction(
            {**values, 24009: {'user_chapter_list': [
                {'id': prerequisite, 'clear_times': 1, 'star_list': [1, 1, 1]}
                for prerequisite in h08_story_rules.MAINLINE_STAGES[stage_id]['prerequisites']
            ]}},
            stage_id, 42, 1, 1_000, 0, _NOW, hero_ids=(), resurrect_times=0,
        )
        self.assertIsNotNone(tx)
        notifications = oath.observe_accepted_event(projector, tx, own, values)
        task_id = hero * 100 + 8
        self.assertEqual(projector._oath_state['tasks'][task_id]['progress'], 1)
        self.assertEqual([row[0] for row in notifications], [14503])

        phase_ids = [hero * 100 + offset for offset in range(5, 9)]
        for ident in phase_ids:
            task = projector._oath_state['tasks'][ident]
            task['progress'] = oath_rules.OATH_TASKS[ident]['need']
        claim = oath.make_business_transaction(14512, {'id': phase_ids}, _NOW + 1)
        rewards = projector.apply(claim, own, values, balances, sources)
        self.assertTrue(rewards)
        self.assertEqual(projector._oath_state['tasks'][task_id]['complete_flag'], 1)

    def test_only_validated_core_win_pairs_advance_410003(self):
        hero = 1049
        projector, own, values, _balances, _sources = _oath_projector(hero)
        task_id = hero * 100 + 5

        normal = {
            'kind': h09_core_normal_projector.KIND, 'target_id': h09_core_normal_projector.TARGET_ID,
            'items': [], 'timestamp': _NOW,
            'request': {'action': 'result', 'body': {
                'battle_id': 71, 'outcome': 1, 'elapsed_ms': 1_000,
            }},
        }
        normal_pair = proficiency_transaction(normal, hero_ids=[hero])
        validate_proficiency_pair(normal, normal_pair, core_normal_state={
            'last_resolution': {'battle_id': 71, 'outcome': 1, 'hero_ids': [hero]},
        })
        with self.assertRaises(ValueError):
            validate_proficiency_pair(normal, normal_pair, core_normal_state={})
        self.assertTrue(oath.observe_accepted_event(projector, normal_pair, own, values))
        self.assertEqual(projector._oath_state['tasks'][task_id]['progress'], 1)

        challenge = {
            'kind': h09_core_challenge_projector.KIND,
            'target_id': h09_core_challenge_projector.PROVIDER_COMMAND,
            'items': [], 'timestamp': _NOW + 1,
            'request': {'action': 'settle', 'body': {
                'battle_id': 72, 'outcome': 'clear', 'hero_ids': [hero],
            }},
        }
        challenge_pair = proficiency_transaction(challenge)
        validate_proficiency_pair(challenge, challenge_pair)
        oath.observe_accepted_event(projector, challenge_pair, own, values)
        self.assertEqual(projector._oath_state['tasks'][task_id]['progress'], 2)

        old_unpaired_challenge = deepcopy(challenge)
        old_unpaired_challenge['request']['body']['battle_id'] = 73
        self.assertFalse(oath.observe_accepted_event(
            projector, old_unpaired_challenge, own, values,
        ))
        loss = deepcopy(normal)
        loss['request']['body']['outcome'] = 0
        self.assertIsNone(proficiency_transaction(loss, hero_ids=[hero]))
        wrong_state = {'last_resolution': {'battle_id': 71, 'outcome': 1, 'hero_ids': [1095]}}
        with self.assertRaises(ValueError):
            validate_proficiency_pair(normal, normal_pair, core_normal_state=wrong_state)

    def test_progress_pushes_include_actual_hero_and_oath_assignment_dtos(self):
        from v5_server.business.h08_seizure_battle import _hero_progress_notifications

        before = {
            14009: {'hero_info_list': [{
                'hero_base_info': {'id': 1049}, 'unlock': 1, 'clear_times': 0,
            }]},
            14503: {'assignment_list': [{'id': 104905, 'progress': 0}], 'send_type': 0},
        }
        after = deepcopy(before)
        after[14009]['hero_info_list'][0]['clear_times'] = 1
        after[14503]['assignment_list'][0]['progress'] = 1
        pushes = _hero_progress_notifications(before, after)
        self.assertEqual([row[0] for row in pushes], [14503, 14007])
        self.assertEqual(pushes[1][2]['hero']['clear_times'], 1)
