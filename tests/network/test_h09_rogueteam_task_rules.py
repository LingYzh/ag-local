from copy import deepcopy
from hashlib import sha256
import json
import unittest
from uuid import uuid4

from v5_server.business import h09_rogueteam_outside as outside_rules
from v5_server.business import h09_rogueteam_task_data as catalog
from v5_server.business import h09_rogueteam_task_rules as rules


def _outside(*, programs=(), relics=(), events=(), difficulties=None, endings=None):
    state = outside_rules.fresh_outside(str(uuid4()))
    collections = {}
    if programs:
        collections['1'] = sorted(programs)
    if events:
        collections['2'] = sorted(events)
    if relics:
        collections['3'] = sorted(relics)
    if collections:
        state['collections'] = collections
    state['difficulty_clears'] = dict(difficulties or {})
    state['ending_clears'] = dict(endings or {})
    outside_rules.validate_outside(state)
    return state


def _task_row(ident, *, progress=0, complete_flag=0, expired_timestamp=0):
    return {
        'id': ident,
        'progress': progress,
        'complete_flag': complete_flag,
        'expired_timestamp': expired_timestamp,
    }


def _achievement_row(ident, *, progress=0, complete_flag=0, achieve_time=0, **extra):
    return {
        'id': ident,
        'progress': progress,
        'complete_flag': complete_flag,
        'achieve_time': achieve_time,
        **extra,
    }


def _full_stats():
    stats = rules.fresh_stats()
    stats['gold_acquired'] = 4000
    stats['programs_acquired'] = 100
    stats['camp_programs'] = {str(camp): 20 for camp in range(1, 7)}
    stats['tactics_acquired'] = {str(camp): 3 for camp in range(1, 7)}
    stats['tactics_total'] = 18
    stats['single_cast_max'] = 5
    stats['win_relic_max'] = 10
    stats['win_program_max'] = 20
    return stats


def _full_outside():
    return _outside(
        programs=catalog.PROGRAM_IDS,
        relics=outside_rules.COLLECTION_IDS[3],
        events=outside_rules.COLLECTION_IDS[2],
        difficulties={str(key): 1 for key in range(1, 5)},
        endings={str(key): 1 for key in (1, 2, 3, 6)},
    )


class RogueTeamTaskRulesTests(unittest.TestCase):
    def test_hash_binding_and_complete_supported_catalog_coverage(self):
        self.assertEqual(rules.RULES_DOCUMENT['task_data_sha256'], catalog.DATA_SHA256)
        self.assertEqual(rules.RULES_SHA256, sha256(json.dumps(
            rules.RULES_DOCUMENT, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
        ).encode('ascii')).hexdigest())
        self.assertEqual(len(catalog.TASK_IDS), 77)
        self.assertEqual(len(catalog.ACHIEVEMENT_IDS), 23)
        self.assertEqual(len(catalog.PROGRAM_IDS), 105)
        self.assertEqual(len(catalog.TACTIC_IDS), 6)

        all_tasks = rules.evaluate_tasks(_full_outside(), _full_stats(), [])
        self.assertEqual(set(all_tasks), set(catalog.TASK_IDS))
        self.assertEqual(all_tasks, {
            ident: catalog.get_task(ident)['need'] for ident in catalog.TASK_IDS
        })

        achievements = rules.evaluate_achievements(_full_outside(), _full_stats())
        passive = {
            ident for ident in catalog.ACHIEVEMENT_IDS
            if catalog.get_achievement(ident)['condition'] == 300011
        }
        self.assertEqual(len(passive), 6)
        self.assertEqual(set(achievements), set(catalog.ACHIEVEMENT_IDS) - passive)
        self.assertEqual(len(achievements), 17)
        self.assertEqual(achievements, {
            ident: catalog.get_achievement(ident)['need'] for ident in achievements
        })

    def test_fresh_stats_is_exact_and_each_call_is_independent(self):
        first = rules.fresh_stats()
        second = rules.fresh_stats()
        self.assertEqual(set(first), rules.STATS_FIELDS)
        self.assertEqual(first['version'], 1)
        self.assertEqual(first['camp_programs'], {str(camp): 0 for camp in range(1, 7)})
        self.assertEqual(first['tactics_acquired'], {str(camp): 0 for camp in range(1, 7)})
        self.assertEqual(first['tactics_total'], 0)
        first['camp_programs']['1'] = 7
        self.assertEqual(second['camp_programs']['1'], 0)
        self.assertIsNone(rules.validate_stats(second))

    def test_dual_camp_acquisition_counts_once_total_and_once_per_native_camp(self):
        dual_id = next(
            ident for ident in catalog.PROGRAM_IDS
            if len(catalog.get_program(ident)['camp']) == 2
        )
        facts = {
            'gold_gain': 0,
            'program_ids': [dual_id, dual_id],
            'tactic_camps': [],
            'single_cast_max': None,
            'victory_held': None,
        }
        before_stats = rules.fresh_stats()
        before_facts = deepcopy(facts)
        after = rules.reduce_facts(before_stats, facts)
        self.assertEqual(after['programs_acquired'], 2)
        camps = catalog.get_program(dual_id)['camp']
        for camp in range(1, 7):
            self.assertEqual(after['camp_programs'][str(camp)], int(camp in camps) * 2)
        self.assertEqual(before_stats, rules.fresh_stats())
        self.assertEqual(facts, before_facts)

    def test_cumulative_program_acquisitions_are_distinct_from_unique_collection(self):
        program_id = next(
            ident for ident in catalog.PROGRAM_IDS
            if catalog.get_program(ident)['camp'] == [1]
        )
        state = _outside(programs=[program_id])
        fresh = rules.fresh_stats()
        initial = rules.evaluate_tasks(state, fresh, [])
        self.assertEqual(initial[30602004], 0)
        self.assertEqual(initial[30602311], 1)

        facts = {
            'gold_gain': 0,
            'program_ids': [program_id, program_id],
            'tactic_camps': [],
            'single_cast_max': None,
            'victory_held': None,
        }
        accumulated = rules.reduce_facts(fresh, facts)
        result = rules.evaluate_tasks(state, accumulated, [])
        self.assertEqual(accumulated['programs_acquired'], 2)
        self.assertEqual(result[30602004], 2)
        self.assertEqual(result[30602311], 1)

    def test_relic_and_event_progress_use_unique_native_illustration_ids(self):
        roots = sorted(outside_rules.ILLUSTRATED_EVENT_IDS)
        children = sorted(outside_rules.COLLECTION_IDS[2] - outside_rules.ILLUSTRATED_EVENT_IDS)
        self.assertTrue(children)
        state = _outside(relics=list(outside_rules.COLLECTION_IDS[3])[:12],
                         events=[roots[0], roots[1], children[0]])
        tasks = rules.evaluate_tasks(state, rules.fresh_stats(), [])
        self.assertEqual(tasks[30602010], 12)
        self.assertEqual(tasks[30602103], 12)
        self.assertEqual(tasks[30602006], 2)
        self.assertEqual(tasks[30602201], 2)

    def test_phase_meta_counts_derived_children_without_claims_or_child_rows(self):
        state = _full_outside()
        stats = _full_stats()
        tasks = rules.evaluate_tasks(state, stats, [])
        for phase_id in rules.PHASE_CHILDREN:
            self.assertEqual(tasks[phase_id], 3)

    def test_phase_meta_counts_claimed_children_without_requiring_all_three(self):
        state = _outside()
        stats = rules.fresh_stats()
        claimed = [
            _task_row(children[0], complete_flag=1)
            for children in rules.PHASE_CHILDREN.values()
        ]
        tasks = rules.evaluate_tasks(state, stats, claimed)
        self.assertEqual({ident: tasks[ident] for ident in rules.PHASE_CHILDREN}, {
            ident: 1 for ident in rules.PHASE_CHILDREN
        })

    def test_phase_meta_preserves_existing_child_progress_before_claim(self):
        phase_id, children = next(iter(rules.PHASE_CHILDREN.items()))
        rows = [
            _task_row(child, progress=catalog.get_task(child)['need'])
            for child in children
        ]
        result = rules.evaluate_tasks(_outside(), rules.fresh_stats(), rows)
        self.assertEqual(result[phase_id], 3)

    def test_unlocked_or_illustrated_endings_are_not_actual_clears(self):
        state = _outside()
        state['legacy_active'] = True
        state['collections']['5'] = [1]
        outside_rules.validate_outside(state)
        stats = rules.fresh_stats()
        tasks = rules.evaluate_tasks(state, stats, [])
        achievements = rules.evaluate_achievements(state, stats)
        self.assertEqual(tasks[30602016], 0)
        self.assertEqual(tasks[30602020], 0)
        self.assertEqual(tasks[30602008], 0)
        self.assertEqual(tasks[30602401], 0)
        self.assertEqual(achievements[63001], 0)
        self.assertEqual(achievements[63006], 0)

        state['difficulty_clears'] = {'2': 1, '3': 1}
        state['ending_clears'] = {'1': 1}
        outside_rules.validate_outside(state)
        tasks = rules.evaluate_tasks(state, stats, [])
        achievements = rules.evaluate_achievements(state, stats)
        self.assertEqual(tasks[30602016], 1)
        self.assertEqual(tasks[30602020], 1)
        self.assertEqual(tasks[30602008], 1)
        self.assertEqual(tasks[30602401], 1)
        self.assertEqual(achievements[63002], 1)
        self.assertEqual(achievements[63006], 1)

    def test_tactic_acquisition_needs_no_win_and_single_cast_is_a_maximum(self):
        facts = {
            'gold_gain': 0,
            'program_ids': [],
            'tactic_camps': [2],
            'single_cast_max': 3,
            'victory_held': None,
        }
        stats = rules.reduce_facts(rules.fresh_stats(), facts)
        stats = rules.reduce_facts(stats, {
            'gold_gain': 0,
            'program_ids': [],
            'tactic_camps': [],
            'single_cast_max': 3,
            'victory_held': None,
        })
        self.assertEqual(stats['tactics_acquired']['2'], 1)
        self.assertEqual(stats['single_cast_max'], 3)
        achievements = rules.evaluate_achievements(_outside(), stats)
        self.assertEqual(achievements[63023], 1)
        self.assertEqual(achievements[63016], 0)

        stats = rules.reduce_facts(stats, {
            'gold_gain': 0,
            'program_ids': [],
            'tactic_camps': [2],
            'single_cast_max': 5,
            'victory_held': None,
        })
        self.assertEqual(stats['tactics_acquired']['2'], 2)
        self.assertEqual(stats['single_cast_max'], 5)
        achievements = rules.evaluate_achievements(_outside(), stats)
        self.assertEqual(achievements[63016], 1)
        self.assertEqual(achievements[63023], 2)

    def test_victory_held_maxima_are_only_updated_by_explicit_victory_facts(self):
        facts = {
            'gold_gain': 0,
            'program_ids': [],
            'tactic_camps': [1],
            'single_cast_max': None,
            'victory_held': None,
        }
        stats = rules.reduce_facts(rules.fresh_stats(), facts)
        self.assertEqual((stats['win_relic_max'], stats['win_program_max']), (0, 0))
        self.assertEqual(rules.evaluate_achievements(_outside(), stats)[63009], 0)
        self.assertEqual(rules.evaluate_achievements(_outside(), stats)[63010], 0)

        won = rules.reduce_facts(stats, {
            'gold_gain': 0,
            'program_ids': [],
            'tactic_camps': [],
            'single_cast_max': None,
            'victory_held': {'relics': 10, 'programs': 20},
        })
        achievements = rules.evaluate_achievements(_outside(), won)
        self.assertEqual(achievements[63009], 1)
        self.assertEqual(achievements[63010], 1)

    def test_passive_kill_achievements_are_not_projected_from_any_aggregate(self):
        stats = rules.fresh_stats()
        stats['single_cast_max'] = 0xffffffff
        state = _full_outside()
        result = rules.evaluate_achievements(state, stats)
        passive = {
            ident for ident in catalog.ACHIEVEMENT_IDS
            if catalog.get_achievement(ident)['condition'] == 300011
        }
        self.assertEqual(len(passive), 6)
        self.assertFalse(passive & set(result))

    def test_bad_stats_facts_outside_and_task_rows_reject_strictly(self):
        invalid_stats = []
        base = rules.fresh_stats()
        bad = deepcopy(base)
        bad['version'] = True
        invalid_stats.append(bad)
        bad = deepcopy(base)
        bad['camp_programs'].pop('6')
        invalid_stats.append(bad)
        bad = deepcopy(base)
        bad['tactics_acquired']['1'] = True
        invalid_stats.append(bad)
        bad = deepcopy(base)
        bad['gold_acquired'] = 0x100000000
        invalid_stats.append(bad)
        bad = deepcopy(base)
        bad['extra'] = 0
        invalid_stats.append(bad)
        bad = deepcopy(base)
        bad['camp_programs']['1'] = 1
        invalid_stats.append(bad)
        bad = deepcopy(base)
        bad['tactics_acquired']['1'] = 1
        invalid_stats.append(bad)
        bad['tactics_total'] = 0
        invalid_stats.append(bad)
        bad = deepcopy(base)
        bad['win_relic_max'] = 65
        invalid_stats.append(bad)
        bad = deepcopy(base)
        bad['win_program_max'] = 1000
        invalid_stats.append(bad)
        for value in invalid_stats:
            with self.subTest(stats=value):
                before = deepcopy(value)
                with self.assertRaises(ValueError):
                    rules.validate_stats(value)
                self.assertEqual(value, before)

        valid_facts = {
            'gold_gain': 0,
            'program_ids': [],
            'tactic_camps': [],
            'single_cast_max': None,
            'victory_held': None,
        }
        invalid_facts = []
        bad = deepcopy(valid_facts)
        bad['unknown'] = 1
        invalid_facts.append(bad)
        bad = deepcopy(valid_facts)
        bad['gold_gain'] = True
        invalid_facts.append(bad)
        bad = deepcopy(valid_facts)
        bad['program_ids'] = [True]
        invalid_facts.append(bad)
        bad = deepcopy(valid_facts)
        bad['program_ids'] = [999999]
        invalid_facts.append(bad)
        bad = deepcopy(valid_facts)
        bad['program_ids'] = [catalog.PROGRAM_IDS[0]] * 106
        invalid_facts.append(bad)
        bad = deepcopy(valid_facts)
        bad['tactic_camps'] = [True]
        invalid_facts.append(bad)
        bad = deepcopy(valid_facts)
        bad['tactic_camps'] = [1, 1]
        invalid_facts.append(bad)
        bad = deepcopy(valid_facts)
        bad['single_cast_max'] = True
        invalid_facts.append(bad)
        bad = deepcopy(valid_facts)
        bad['victory_held'] = {'relics': True, 'programs': 0}
        invalid_facts.append(bad)
        bad = deepcopy(valid_facts)
        bad['victory_held'] = {'relics': 65, 'programs': 0}
        invalid_facts.append(bad)
        for value in invalid_facts:
            with self.subTest(facts=value if len(str(value)) < 100 else 'oversized'):
                before = deepcopy(value)
                with self.assertRaises(ValueError):
                    rules.reduce_facts(base, value)
                self.assertEqual(value, before)

        invalid_rows = [
            None,
            [_task_row(30602002), _task_row(30602002)],
            [_task_row(30602002, progress=True)],
            [_task_row(30602002, complete_flag=True)],
            [{**_task_row(30602002), 'extra': 1}],
            [_task_row(999999, expired_timestamp=0x100000000)],
        ]
        for rows in invalid_rows:
            with self.subTest(rows=rows):
                with self.assertRaises(ValueError):
                    rules.evaluate_tasks(_outside(), base, rows)

        invalid_outside = _outside()
        invalid_outside['collections'] = {'3': [True]}
        with self.assertRaises(ValueError):
            rules.evaluate_tasks(invalid_outside, base, [])

    def test_overflow_rejects_atomically_for_each_additive_counter_family(self):
        cases = []

        stats = rules.fresh_stats()
        stats['gold_acquired'] = 0xfffffffe
        cases.append((stats, {'gold_gain': 2, 'program_ids': [], 'tactic_camps': [],
                              'single_cast_max': None, 'victory_held': None}))

        program_id = next(
            ident for ident in catalog.PROGRAM_IDS
            if catalog.get_program(ident)['camp'] == [1]
        )
        stats = rules.fresh_stats()
        stats['programs_acquired'] = 0xffffffff
        cases.append((stats, {'gold_gain': 0, 'program_ids': [program_id], 'tactic_camps': [],
                              'single_cast_max': None, 'victory_held': None}))

        stats = rules.fresh_stats()
        stats['programs_acquired'] = 0xffffffff
        stats['camp_programs']['1'] = 0xffffffff
        cases.append((stats, {'gold_gain': 0, 'program_ids': [program_id], 'tactic_camps': [],
                              'single_cast_max': None, 'victory_held': None}))

        stats = rules.fresh_stats()
        stats['tactics_acquired']['1'] = 0xffffffff
        stats['tactics_total'] = 0xffffffff
        cases.append((stats, {'gold_gain': 0, 'program_ids': [], 'tactic_camps': [1],
                              'single_cast_max': None, 'victory_held': None}))

        stats = rules.fresh_stats()
        stats['tactics_total'] = 0xffffffff
        cases.append((stats, {'gold_gain': 0, 'program_ids': [], 'tactic_camps': [1],
                              'single_cast_max': None, 'victory_held': None}))

        for stats, facts in cases:
            with self.subTest(counter=stats):
                before_stats, before_facts = deepcopy(stats), deepcopy(facts)
                with self.assertRaisesRegex(ValueError, 'stats-overflow'):
                    rules.reduce_facts(stats, facts)
                self.assertEqual(stats, before_stats)
                self.assertEqual(facts, before_facts)

    def test_successful_reduction_deepcopies_and_mutating_result_cannot_change_inputs(self):
        stats = rules.fresh_stats()
        facts = {
            'gold_gain': 7,
            'program_ids': [catalog.PROGRAM_IDS[0]],
            'tactic_camps': [1],
            'single_cast_max': 4,
            'victory_held': {'relics': 2, 'programs': 3},
        }
        before_stats, before_facts = deepcopy(stats), deepcopy(facts)
        result = rules.reduce_facts(stats, facts)
        self.assertEqual(stats, before_stats)
        self.assertEqual(facts, before_facts)
        result['camp_programs']['1'] = 999
        result['tactics_acquired']['1'] = 999
        self.assertEqual(stats, before_stats)

    def test_evaluators_do_not_mutate_inputs_and_preserve_unrelated_task_rows(self):
        state = _outside()
        stats = rules.fresh_stats()
        rows = [_task_row(30602002), _task_row(987654, progress=8)]
        before = deepcopy((state, stats, rows))
        tasks = rules.evaluate_tasks(state, stats, rows)
        achievements = rules.evaluate_achievements(state, stats)
        self.assertEqual((state, stats, rows), before)
        self.assertEqual(tasks[30602002], 0)
        self.assertEqual(rows[1], _task_row(987654, progress=8))
        self.assertEqual(len(achievements), 17)

    def test_adoption_baselines_increment_from_trusted_published_progress(self):
        camp1_program = next(
            ident for ident in catalog.PROGRAM_IDS
            if catalog.get_program(ident)['camp'] == [1]
        )
        camp4_program = next(
            ident for ident in catalog.PROGRAM_IDS
            if catalog.get_program(ident)['camp'] == [4]
        )
        state = _outside(programs=[camp1_program])
        old_tasks = [
            _task_row(30602002, progress=1500),
            _task_row(30602018, progress=100),
            _task_row(30602004, progress=4),
            _task_row(30602012, progress=2),
            _task_row(30602003, progress=3),
            _task_row(30602015, progress=5),
            _task_row(30602019, progress=4),
        ]
        camp1_achievement = next(
            ident for ident in catalog.ACHIEVEMENT_IDS
            if catalog.get_achievement(ident)['condition'] == 300009
            and catalog.get_achievement(ident)['parameter'][1] == 1
        )
        old_achievements = [
            _achievement_row(camp1_achievement, progress=2, name='old provider field')
        ]
        before = deepcopy((state, old_tasks, old_achievements))
        adopted = rules.adopt_stats(state, old_tasks, old_achievements)
        self.assertEqual((state, old_tasks, old_achievements), before)
        self.assertEqual(adopted['gold_acquired'], 1500)
        self.assertEqual(adopted['programs_acquired'], 4)
        self.assertEqual(adopted['camp_programs'], {
            '1': 1, '2': 0, '3': 0, '4': 3, '5': 0, '6': 0,
        })
        self.assertEqual(adopted['tactics_acquired'], {
            '1': 2, '2': 0, '3': 0, '4': 0, '5': 0, '6': 0,
        })
        self.assertEqual(adopted['tactics_total'], 5)

        after = rules.reduce_facts(adopted, {
            'gold_gain': 1,
            'program_ids': [camp4_program],
            'tactic_camps': [1],
            'single_cast_max': None,
            'victory_held': None,
        })
        self.assertEqual(after['gold_acquired'], 1501)
        self.assertEqual(after['programs_acquired'], 5)
        self.assertEqual(after['camp_programs']['4'], 4)
        self.assertEqual(after['tactics_acquired']['1'], 3)
        self.assertEqual(after['tactics_total'], 6)
        progress = rules.evaluate_tasks(state, after, [])
        self.assertEqual(progress[30602018], 1501)
        self.assertEqual(progress[30602004], 5)
        self.assertEqual(progress[30602003], 4)
        self.assertEqual(progress[30602015], 4)
        self.assertEqual(progress[30602019], 6)
        achievements = rules.evaluate_achievements(state, after)
        self.assertEqual(achievements[camp1_achievement], 3)

    def test_adoption_retains_unknown_tactic_total_without_inventing_camp(self):
        old_tasks = [
            _task_row(30602015, progress=5),
            _task_row(30602003, progress=5),
        ]
        adopted = rules.adopt_stats(_outside(), old_tasks, [])
        self.assertEqual(adopted['tactics_total'], 5)
        self.assertEqual(adopted['tactics_acquired'], {str(camp): 0 for camp in range(1, 7)})
        self.assertEqual(adopted['camp_programs']['4'], 5)
        self.assertEqual(adopted['programs_acquired'], 5)

        after = rules.reduce_facts(adopted, {
            'gold_gain': 0,
            'program_ids': [],
            'tactic_camps': [2],
            'single_cast_max': None,
            'victory_held': None,
        })
        self.assertEqual(after['tactics_total'], 6)
        self.assertEqual(after['tactics_acquired'], {
            '1': 0, '2': 1, '3': 0, '4': 0, '5': 0, '6': 0,
        })

    def test_adoption_counts_unique_dual_camp_program_in_both_camps_once_total(self):
        dual_id = next(
            ident for ident in catalog.PROGRAM_IDS
            if len(catalog.get_program(ident)['camp']) == 2
        )
        camps = catalog.get_program(dual_id)['camp']
        adopted = rules.adopt_stats(_outside(programs=[dual_id]), [], [])
        self.assertEqual(adopted['programs_acquired'], 1)
        for camp in range(1, 7):
            self.assertEqual(adopted['camp_programs'][str(camp)], int(camp in camps))

    def test_adoption_uses_progress_only_for_statistics_not_claim_flags_or_time(self):
        old_tasks = [
            _task_row(30602002, complete_flag=1),
            _task_row(30602004, complete_flag=1),
            _task_row(30602003, complete_flag=1),
            _task_row(30602015, complete_flag=1),
            _task_row(30602019, complete_flag=1),
        ]
        old_achievements = [
            _achievement_row(ident, complete_flag=1, achieve_time=123)
            for ident in catalog.ACHIEVEMENT_IDS
            if catalog.get_achievement(ident)['condition'] in (300009, 300012, 300013, 300014)
        ]
        adopted = rules.adopt_stats(_outside(), old_tasks, old_achievements)
        self.assertEqual(adopted['gold_acquired'], 0)
        self.assertEqual(adopted['programs_acquired'], 0)
        self.assertEqual(adopted['camp_programs'], {str(camp): 0 for camp in range(1, 7)})
        self.assertEqual(adopted['tactics_acquired'], {str(camp): 0 for camp in range(1, 7)})
        self.assertEqual(adopted['tactics_total'], 0)
        self.assertEqual(adopted['single_cast_max'], 0)
        self.assertEqual(adopted['win_relic_max'], 0)
        self.assertEqual(adopted['win_program_max'], 0)

        proven = rules.adopt_stats(_outside(), [], [
            _achievement_row(63016, progress=1),
            _achievement_row(63009, progress=1),
            _achievement_row(63010, progress=1),
        ])
        self.assertEqual(proven['single_cast_max'], 5)
        self.assertEqual(proven['win_relic_max'], 10)
        self.assertEqual(proven['win_program_max'], 20)

    def test_adoption_rejects_duplicate_and_malformed_snapshot_rows_atomically(self):
        duplicate_task = [_task_row(30602002, progress=1), _task_row(30602002, progress=2)]
        bad_task = [_task_row(30602002, progress=True)]
        bad_achievement = [_achievement_row(63011, progress=True)]
        invalid_inputs = [
            (duplicate_task, []),
            (bad_task, []),
            ([], bad_achievement),
            ([], [_achievement_row(True, progress=1)]),
            ([], [{'id': 63011, 'progress': 1, 'complete_flag': 0}]),
            (None, []),
            ([], None),
        ]
        invalid_inputs.extend(
            ([], [_achievement_row(ident, progress=1), _achievement_row(ident, progress=2)])
            for ident in (63011, 63016, 63009, 63010)
        )
        for task_rows, achievement_rows in invalid_inputs:
            with self.subTest(task_rows=task_rows, achievement_rows=achievement_rows):
                before = deepcopy((task_rows, achievement_rows))
                with self.assertRaises(ValueError):
                    rules.adopt_stats(_outside(), task_rows, achievement_rows)
                self.assertEqual((task_rows, achievement_rows), before)

    def test_adoption_rejects_tactic_total_overflow(self):
        tactic_rows = [
            _achievement_row(ident, progress=0xffffffff)
            for ident in rules._TACTIC_ACHIEVEMENT_BY_CAMP.values()
        ]
        before = deepcopy(tactic_rows)
        with self.assertRaisesRegex(ValueError, 'stats-overflow'):
            rules.adopt_stats(_outside(), [], tactic_rows)
        self.assertEqual(tactic_rows, before)


if __name__ == '__main__':
    unittest.main()
