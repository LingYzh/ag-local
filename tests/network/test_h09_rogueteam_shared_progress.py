from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace
import unittest

from v5_server.business import h07_task_rewards as task_owner
from v5_server.business import h08_achievement as achievement_owner
from v5_server.business import h09_rogueteam_outside as outside_rules
from v5_server.business import h09_rogueteam_projector as mode
from v5_server.business import h09_rogueteam_progression as progression
from v5_server.business import h09_rogueteam_run_state as run_state
from v5_server.business import h09_rogueteam_shared_progress as shared
from v5_server.business import h09_rogueteam_task_data as catalog
from v5_server.business import h09_rogueteam_task_rules as task_rules


SAVE_ID = '11111111-1111-4abc-8def-111111111111'
NOW = 1_800_000_000


def _task_row(ident, *, progress=0, complete_flag=0, expired_timestamp=0):
    return {
        'id': ident,
        'progress': progress,
        'complete_flag': complete_flag,
        'expired_timestamp': expired_timestamp,
    }


def _achievement_row(ident, *, progress=0, complete_flag=0, achieve_time=0):
    return {
        'id': ident,
        'progress': progress,
        'complete_flag': complete_flag,
        'achieve_time': achieve_time,
    }


def _outside(*, dual_program=None, difficulties=None):
    state = outside_rules.fresh_outside(SAVE_ID)
    if dual_program is not None:
        state['collections'] = dict(state['collections'])
        state['collections']['1'] = [dual_program]
    state['difficulty_clears'] = dict(difficulties or {})
    outside_rules.validate_outside(state)
    return state


def _facts(*, program_ids=(), tactic_camps=(), gold_gain=0):
    return task_rules.reduce_facts(task_rules.fresh_stats(), {
        'gold_gain': gold_gain,
        'program_ids': list(program_ids),
        'tactic_camps': list(tactic_camps),
        'single_cast_max': None,
        'victory_held': None,
    })


def _v2_state(outside, stats):
    state = {
        'version': 2,
        'save_id': SAVE_ID,
        'revision': 0,
        'last_time': NOW,
        'outside': deepcopy(outside),
        'metadata': {'_next_run': 1, 'single_cast_max': 0, 'active': None},
        'new_items': [],
        'recent_report': None,
        'stats': deepcopy(stats),
    }
    run_state.validate_state(state)
    return state


def _transaction():
    return {
        'kind': 'rogueteam_v1',
        'target_id': mode.intents.TEMPLATE_ID,
        'items': [],
        'timestamp': NOW,
        'request': {'intent': {
            'policy': mode.intents.RULES_SHA256,
            'save_id': SAVE_ID,
            'revision': 0,
            'state_sha256': '0' * 64,
            'context_sha256': '0' * 64,
            'timestamp': NOW,
            'action': 'technology',
            'body': {
                'template_id': mode.intents.TEMPLATE_ID,
                'tree_id': min(progression.NODE_IDS),
            },
            'random_tape': [],
        }},
    }


def _after_mode(state, effects=None):
    after = mode.Projector({0: {'fresh_policy_version': 10}})
    after._state = deepcopy(state)
    after._changed = True
    after._effects = {} if effects is None else deepcopy(effects)
    after.validate_current()
    return after


class RogueTeamSharedProgressTests(unittest.TestCase):
    def test_contract_fingerprint_binds_frozen_task_rules(self):
        fingerprint = sha256(json.dumps(
            shared.RULES_DOCUMENT, sort_keys=True, separators=(',', ':'),
            ensure_ascii=True,
        ).encode('ascii')).hexdigest()
        self.assertEqual(shared.RULES_SHA256, fingerprint)
        self.assertEqual(shared.RULES_DOCUMENT['task_rules_sha256'], task_rules.RULES_SHA256)
        self.assertEqual(shared.RULES_DOCUMENT['task_data_sha256'], catalog.DATA_SHA256)
        self.assertEqual(len(catalog.TASK_IDS), 77)
        self.assertEqual(len(catalog.ACHIEVEMENT_IDS), 23)

    def test_task_rows_preserve_claim_expiry_and_missing_unknown(self):
        outside = _outside()
        stats = _facts(gold_gain=4000, program_ids=catalog.PROGRAM_IDS[:10])
        current = [
            _task_row(30602002, progress=17, complete_flag=1),
            _task_row(30602003, progress=2, expired_timestamp=NOW - 1),
            _task_row(30602004, progress=4, expired_timestamp=NOW + 30),
        ]
        original = deepcopy(current)

        projected = shared.project_tasks(outside, stats, current, NOW)
        by_id = {row['id']: row for row in projected}

        self.assertEqual([row['id'] for row in projected], sorted(row['id'] for row in projected))
        self.assertEqual(by_id[30602002], current[0])
        self.assertEqual(by_id[30602003], current[1])
        self.assertEqual(by_id[30602004]['progress'], 10)
        self.assertEqual(by_id[30602004]['expired_timestamp'], NOW + 30)
        self.assertEqual(by_id[30602004]['complete_flag'], 0)
        self.assertNotIn(30602007, by_id)
        self.assertEqual(current, original)
        by_id[30602004]['progress'] = 0
        self.assertEqual(current[2]['progress'], 4)

    def test_fresh_empty_rows_are_zero_and_phase_meta_uses_unclaimed_children(self):
        outside = _outside()
        empty_stats = task_rules.fresh_stats()
        fresh_rows = shared.project_tasks(outside, empty_stats, [], NOW, fresh=True)
        self.assertEqual(len(fresh_rows), 77)
        self.assertEqual([row['id'] for row in fresh_rows], sorted(catalog.TASK_IDS))
        self.assertTrue(all(row['progress'] == row['complete_flag'] == row['expired_timestamp'] == 0
                            for row in fresh_rows))

        stats = _facts(gold_gain=300)
        projected = shared.project_tasks(outside, stats, [], NOW, fresh=True)
        by_id = {row['id']: row for row in projected}
        self.assertEqual(by_id[30602002]['progress'], 300)
        self.assertEqual(by_id[30602002]['complete_flag'], 0)
        self.assertEqual(by_id[30602001]['progress'], 1)
        self.assertEqual(by_id[30602001]['complete_flag'], 0)

    def test_actual_dual_camp_program_and_tactic_facts_feed_1006_1007_and_achievement(self):
        dual_program = next(
            ident for ident in catalog.PROGRAM_IDS
            if set(catalog.get_program(ident)['camp']) == {1, 4}
        )
        outside = _outside(dual_program=dual_program)
        stats = _facts(program_ids=[dual_program], tactic_camps=[4])
        self.assertEqual(stats['programs_acquired'], 1)
        self.assertEqual(stats['camp_programs']['1'], 1)
        self.assertEqual(stats['camp_programs']['4'], 1)
        self.assertEqual(stats['tactics_total'], 1)
        self.assertEqual(stats['tactics_acquired']['4'], 1)

        ids = (30602003, 30602004, 30602015, 30602311, 30602341)
        current = [_task_row(ident) for ident in ids]
        projected = shared.project_tasks(outside, stats, current, NOW)
        by_id = {row['id']: row for row in projected}
        # Cumulative type-1006 rows see accepted acquisitions; type-1007 rows
        # see the same native dual-camp ID once in each illustrated camp.
        self.assertEqual(by_id[30602003]['progress'], 1)
        self.assertEqual(by_id[30602004]['progress'], 1)
        self.assertEqual(by_id[30602015]['progress'], 1)
        self.assertEqual(by_id[30602311]['progress'], 1)
        self.assertEqual(by_id[30602341]['progress'], 1)

        achievement_rows = shared.project_achievements(outside, stats, [], NOW)
        achievements = {row['id']: row for row in achievement_rows}
        self.assertEqual(achievements[63013]['progress'], 1)
        self.assertEqual(achievements[63013]['complete_flag'], 0)

    def test_achievement_flags_times_and_passive_rows_are_preserved(self):
        outside = _outside(difficulties={'1': 1, '2': 1})
        stats = _facts(tactic_camps=[4])
        passive = next(
            ident for ident in catalog.ACHIEVEMENT_IDS
            if catalog.get_achievement(ident)['condition'] == 300011
        )
        rows = [
            _achievement_row(63001, progress=0, complete_flag=8, achieve_time=7),
            _achievement_row(63013, progress=1, complete_flag=0, achieve_time=71),
            _achievement_row(passive, progress=12, complete_flag=0, achieve_time=21),
        ]
        original = deepcopy(rows)
        projected = shared.project_achievements(outside, stats, rows, NOW)
        by_id = {row['id']: row for row in projected}

        self.assertEqual(by_id[63001], original[0])
        self.assertEqual(by_id[63013], original[1])
        self.assertEqual(by_id[passive], original[2])
        self.assertEqual(by_id[63002], _achievement_row(63002, progress=1, achieve_time=NOW))
        passive_ids = {
            ident for ident in catalog.ACHIEVEMENT_IDS
            if catalog.get_achievement(ident)['condition'] == 300011
        }
        self.assertTrue((passive_ids - {passive}).isdisjoint(by_id))
        self.assertEqual(rows, original)

    def test_bad_types_unknown_ids_extras_and_duplicates_reject_without_mutation(self):
        outside = _outside()
        stats = task_rules.fresh_stats()
        bad_task_sets = [
            [_task_row(30602002, progress=True)],
            [_task_row(1)],
            [{**_task_row(30602002), 'extra': 1}],
            [_task_row(30602002), _task_row(30602002)],
        ]
        for rows in bad_task_sets:
            before = deepcopy((outside, stats, rows))
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                shared.project_tasks(outside, stats, rows, NOW)
            self.assertEqual((outside, stats, rows), before)
        with self.assertRaises(ValueError):
            shared.project_tasks(outside, stats, [], NOW, fresh=1)
        with self.assertRaises(ValueError):
            shared.project_tasks(outside, stats, [], True, fresh=False)

        bad_achievement_sets = [
            [_achievement_row(63001, progress=True)],
            [_achievement_row(1)],
            [{**_achievement_row(63001), 'extra': 1}],
            [_achievement_row(63001), _achievement_row(63001)],
        ]
        for rows in bad_achievement_sets:
            before = deepcopy((outside, stats, rows))
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                shared.project_achievements(outside, stats, rows, NOW)
            self.assertEqual((outside, stats, rows), before)
        with self.assertRaises(ValueError):
            shared.project_achievements(outside, stats, [], True)

    def test_both_owners_apply_the_same_helper_projection_and_preserve_unowned_rows(self):
        dual_program = next(
            ident for ident in catalog.PROGRAM_IDS
            if set(catalog.get_program(ident)['camp']) == {1, 4}
        )
        outside = _outside(dual_program=dual_program, difficulties={'1': 1})
        stats = _facts(program_ids=[dual_program], tactic_camps=[4])
        state = _v2_state(outside, stats)
        task_ids = (30602003, 30602004, 30602015, 30602311, 30602341)
        input_tasks = [_task_row(ident) for ident in task_ids]
        expected_task_targets = task_rules.evaluate_tasks(outside, stats, input_tasks)
        expected_achievement_targets = task_rules.evaluate_achievements(outside, stats)
        after = _after_mode(state, {
            'task_targets': expected_task_targets,
            'achievement_targets': expected_achievement_targets,
        })
        transaction = _transaction()

        task_values = {
            10503: {'timestamp': NOW},
            28001: {'assignment_list': deepcopy(input_tasks)},
        }
        task_projector = task_owner.TaskProjector(task_values)
        task_input = [deepcopy(task_projector.tasks[ident]) for ident in task_ids]
        expected_tasks = shared.project_tasks(outside, stats, task_input, NOW, fresh=False)
        task_changes = task_projector.observe_rogueteam_transition(transaction, after)
        actual_tasks = [task_projector.tasks[ident] for ident in sorted(task_ids)]
        self.assertEqual(actual_tasks, expected_tasks)
        self.assertTrue(task_changes)

        unknown_before = {
            'id': 1_000_001, 'progress': 2, 'complete_flag': 0,
            'achieve_time': 3, 'opaque': {'keep': True},
        }
        rogue_existing = {
            **_achievement_row(63013), 'opaque': {'keep': 'rogue-extra'},
        }
        unknown_after = {
            'id': 1_000_002, 'progress': 4, 'complete_flag': 2,
            'achieve_time': 5, 'opaque': 'keep-order',
        }
        achievement_values = {53001: {
            'achievement_list': [unknown_before, rogue_existing, unknown_after],
            'story_line': [],
        }}
        achievement_projector = achievement_owner.Projector(achievement_values)
        normalized = [
            {field: rogue_existing[field] for field in (
                'id', 'progress', 'complete_flag', 'achieve_time')},
        ]
        expected_achievements = shared.project_achievements(
            outside, stats, normalized, NOW,
        )
        self.assertTrue(achievement_projector.observe_rogueteam_transition(transaction, after))
        actual_provider_rows = achievement_projector._provider['achievement_list']
        actual_rogue_rows = sorted(
            (row for row in actual_provider_rows
             if row['id'] in catalog.ACHIEVEMENT_IDS),
            key=lambda row: row['id'],
        )
        self.assertEqual([
            {field: row[field] for field in (
                'id', 'progress', 'complete_flag', 'achieve_time')}
            for row in actual_rogue_rows
        ], expected_achievements)
        self.assertEqual(actual_provider_rows[:3][0], unknown_before)
        self.assertEqual(actual_provider_rows[:3][2], unknown_after)
        self.assertEqual(
            [row['id'] for row in actual_provider_rows[:3]],
            [unknown_before['id'], 63013, unknown_after['id']],
        )
        self.assertEqual(actual_provider_rows[1]['opaque'], rogue_existing['opaque'])

        before_tasks = deepcopy(task_projector.tasks)
        with self.assertRaises(ValueError):
            task_projector.observe_rogueteam_transition(transaction, object())
        self.assertEqual(task_projector.tasks, before_tasks)
        before_provider = deepcopy(achievement_projector._provider)
        with self.assertRaises(ValueError):
            achievement_projector.observe_rogueteam_transition(transaction, object())
        self.assertEqual(achievement_projector._provider, before_provider)

    def test_role_replay_uses_typed_after_projector_and_records_published_task_rows(self):
        outside = _outside(difficulties={'1': 1})
        stats = _facts(gold_gain=300)
        state = _v2_state(outside, stats)
        transaction = _transaction()
        task_ids = (30602001, 30602002)
        current = [_task_row(ident) for ident in task_ids]
        after = _after_mode(state, {
            'task_targets': task_rules.evaluate_tasks(outside, stats, current),
        })
        proof_values = {'keep': 'before'}
        proof = {
            'transaction': deepcopy(transaction),
            'after_projector': after,
            'values': proof_values,
        }
        runtime = SimpleNamespace(
            store=SimpleNamespace(heads={'role': SimpleNamespace(count=0)}),
            event_proofs={('role', 1): proof},
        )

        class Checkpoint:
            strict = True

            def __init__(self):
                self.runtime = runtime

            def restore(self, _context, _ledger, _now):
                return None

            def remember(self, _context, _ledger, _state):
                return None

        values = {
            10503: {'timestamp': NOW},
            28001: {'assignment_list': current},
        }
        projected = task_owner.project_task_state(
            values, {'role_transactions': [transaction]}, NOW,
            checkpoint=Checkpoint(),
        )
        expected = shared.project_tasks(
            outside, stats, current, NOW, fresh=False,
        )
        self.assertEqual([projected.tasks[ident] for ident in sorted(task_ids)], expected)
        self.assertEqual(proof_values['keep'], 'before')
        self.assertEqual(proof_values['rogueteam_after_published_tasks'], expected)


if __name__ == '__main__':
    unittest.main()
