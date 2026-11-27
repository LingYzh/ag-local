"""Typed task observations; inherited claim state is never manufactured."""
from copy import deepcopy
from unittest import TestCase

from v5_server.business import h07_task_rewards as tasks
from v5_server.business import h09_pinball as engine
from v5_server.business import h09_pinball_projector as mode
from v5_server.business import h09_pinball_rules as rules
from v5_server.business import h09_pinball_task_rules as task_rules

NOW = 1800000000
SAVE = '11111111-1111-4111-8111-111111111111'


class PinballTaskTests(TestCase):
    def values(self, *, fresh=True, rows=()):
        values = {24009: {'user_chapter_list': []},
                  28001: {'assignment_list': list(rows)},
                  -89: {'version': 1, 'save_id': SAVE, 'legacy_task_progress': {}}}
        if fresh:
            values[0] = {'fresh_policy_version': 10}
        else:
            values[89401] = engine.render(engine.fresh_state(SAVE, NOW, fresh=True))
            values[-89]['legacy_task_progress'] = {row['id']: deepcopy(row) for row in rows}
        return values

    def accept(self, projected, values, action, body):
        before = deepcopy(projected)
        own, balances, sources = {}, {2: 50}, {2: 15009}
        tx = mode.make_intent(projected, action, body, NOW, values)
        after, _, _ = projected.preview(tx, own, values, balances, sources)
        proof_values = deepcopy(values)
        proof_values.update(pinball_before_own=own, pinball_before_balances=balances,
                            pinball_before_sources=sources)
        proof = {'transaction': deepcopy(tx), 'before_projector': before,
                 'after_projector': after, 'values': proof_values}
        return after, tx, proof

    def test_complete_current_tasks_from_typed_natural_play(self):
        values = self.values()
        projector, consumer = mode.Projector(values), tasks.TaskProjector(values)
        self.assertEqual(len(set(consumer.tasks) & task_rules.TASK_IDS), 35)
        self.assertTrue(all(consumer.tasks[ident]['progress'] == 0 for ident in task_rules.TASK_IDS))
        for stage in range(40601, 40613):
            if stage == 40605:
                action = engine.ACTION_BOSS_FINISH
                body = {'stage_id': stage, 'barrier_id': 5300105, 'from_battle': True, 'win': True}
            else:
                action = engine.ACTION_FINISH
                body = {'stage_id': stage, 'score': 0, 'harm': 10000}
            projector, tx, proof = self.accept(projector, values, action, body)
            consumer.observe_pinball_transition(tx, proof)
        projector, tx, proof = self.accept(projector, values, engine.ACTION_FINISH,
            {'stage_id': 40650, 'score': 60000, 'harm': 0})
        consumer.observe_pinball_transition(tx, proof)
        projector, tx, proof = self.accept(projector, values, engine.ACTION_FINISH,
            {'stage_id': 40650, 'score': 40000, 'harm': 0})
        consumer.observe_pinball_transition(tx, proof)
        for ident, row in task_rules.TASKS.items():
            self.assertEqual(consumer.tasks[ident]['progress'], row['need'], ident)
            self.assertEqual(consumer.tasks[ident]['complete_flag'], 0)
        self.assertFalse(set(consumer.tasks) & (set(rules.TASKS) - task_rules.TASK_IDS))
        self.assertEqual(projector._state['story_harm'], 110000)
        self.assertEqual(projector._state['challenge_score'], 60000)
        self.assertEqual(projector._state['challenge_points'], 100000)

    def test_inherited_missing_claimed_expired_and_equip_do_not_rearm(self):
        rows = ({'id': 40604001, 'progress': 1, 'complete_flag': 1, 'expired_timestamp': 0},
                {'id': 40605001, 'progress': 0, 'complete_flag': 0, 'expired_timestamp': NOW - 1},
                {'id': 40605013, 'progress': 3000, 'complete_flag': 0, 'expired_timestamp': 0})
        values = self.values(fresh=False, rows=rows)
        projector, consumer = mode.Projector(values), tasks.TaskProjector(values)
        self.assertFalse(task_rules.TASK_IDS - set(row['id'] for row in rows) & set(consumer.tasks))
        projector, tx, proof = self.accept(projector, values, engine.ACTION_EQUIP,
            {'activity_id': 3840801, 'skill_list': []})
        self.assertEqual(consumer.observe_pinball_transition(tx, proof), [])
        projector, tx, proof = self.accept(projector, values, engine.ACTION_FINISH,
            {'stage_id': 40601, 'score': 0, 'harm': 6000})
        consumer.observe_pinball_transition(tx, proof)
        self.assertEqual(consumer.tasks[40604001], rows[0])
        self.assertEqual(consumer.tasks[40605001], rows[1])
        self.assertEqual(consumer.tasks[40605013]['progress'], 9000)
        self.assertEqual(set(consumer.tasks), {row['id'] for row in rows})
        self.assertFalse(projector._state['statistics_known'])

    def test_full_proof_binding_and_raw_observer_rejection(self):
        values = self.values()
        projected, tx, proof = self.accept(mode.Projector(values), values,
            engine.ACTION_FINISH, {'stage_id': 40601, 'score': 0, 'harm': 10000})
        for mutation in ('transaction', 'after_projector', 'values'):
            broken = deepcopy(proof)
            if mutation == 'transaction':
                broken[mutation]['timestamp'] += 1
            elif mutation == 'after_projector':
                broken[mutation]._state['story_harm'] += 1
            else:
                del broken[mutation][-89]
            consumer = tasks.TaskProjector(values)
            before = deepcopy(consumer.tasks)
            with self.assertRaises(ValueError):
                consumer.observe_pinball_transition(tx, broken)
            self.assertEqual(consumer.tasks, before)
        with self.assertRaisesRegex(ValueError, 'pinball-transition-proof-required'):
            tasks.TaskProjector(values).observe_transaction(tx)
        self.assertNotEqual(tasks.RULES_SHA256, tasks.FRESH_INITIALIZATION_RULES_SHA256)
        self.assertEqual(tasks.FRESH_INITIALIZATION_RULES_SHA256,
            '1623933ba2c3f6650ad97210a943def03463c6219aad4a31f195e897ccf87270')
