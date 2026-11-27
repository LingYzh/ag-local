import copy
from types import SimpleNamespace
import unittest

from v5_server.business import h07_task_rewards as task
from v5_server.business import h09_warchess as chess


def row(ident, progress=0, complete=0, expires=0):
    return dict(id=ident, progress=progress, complete_flag=complete, expired_timestamp=expires)


def transaction():
    return dict(kind='warchess_interact', target_id=1, items=[], timestamp=1800000000,
                request={'body': {}, 'choices': [], 'run': 1,
                         'save_id': 'f8b92d94-d246-405b-888e-92f2a8e42eb7'})


def after_projector():
    provider = chess.fresh_provider()
    target = next(row for group in provider['chess_map_list'] for row in group['chapter_info']
                  if row['chapter_id'] == 4040100)
    target['box'] = [{'id': 10203, 'num': 2}, {'id': 10204, 'num': 2}]
    return chess.Projector({49001: provider})


class Checkpoint:
    strict = True
    def __init__(self, proof):
        self.runtime = SimpleNamespace(event_proofs={} if proof is None else {('role', 1): proof},
            store=SimpleNamespace(heads={'role': SimpleNamespace(count=0)}))
    def restore(self, *_):
        return None
    def remember(self, *_):
        pass


class WarchessTaskTests(unittest.TestCase):
    def test_existing_permanent_rows_only_and_no_overwrite_claimed_or_expired(self):
        values = {28001: {'assignment_list': [row(40300), row(40306, complete=1),
                  row(40317, expires=1799999999), row(40401), row(40500)]}}
        p = task.TaskProjector(values)
        changes = p.observe_warchess_transition(transaction(), after_projector())
        self.assertEqual({r['id']: r['progress'] for r in changes}, {40300: 1, 40401: 2, 40500: 1})
        self.assertEqual(p.tasks[40306]['progress'], 0)
        self.assertEqual(p.tasks[40317]['progress'], 0)
        self.assertNotIn(40600001, p.tasks)
        self.assertEqual(p.observe_warchess_transition(transaction(), after_projector()), [])

    def test_strict_proof_bound_to_exact_transaction(self):
        values = {28001: {'assignment_list': [row(40300)]}}
        tx = transaction()
        settings = {'role_transactions': [tx]}
        with self.assertRaises(ValueError):
            task.project_task_state(values, settings, checkpoint=Checkpoint(None))
        wrong = copy.deepcopy(tx)
        wrong['request']['run'] = 2
        with self.assertRaises(ValueError):
            task.project_task_state(values, settings, checkpoint=Checkpoint({'transaction': wrong, 'after_projector': after_projector()}))
        tx_with_number = copy.deepcopy(tx)
        tx_with_number['request']['body']['param'] = 1
        same_by_python = copy.deepcopy(tx_with_number)
        same_by_python['request']['body']['param'] = True
        with self.assertRaises(ValueError):
            task.project_task_state(values, {'role_transactions': [tx_with_number]},
                                    checkpoint=Checkpoint({'transaction': same_by_python, 'after_projector': after_projector()}))
        p = task.project_task_state(values, settings, checkpoint=Checkpoint({'transaction': tx, 'after_projector': after_projector()}))
        self.assertEqual(p.tasks[40300]['progress'], 1)
        with self.assertRaises(ValueError):
            task.TaskProjector(values).observe_transaction(tx)

    def test_nonzero_head_and_multiple_pending_proofs_are_one_based(self):
        values = {28001:{'assignment_list':[row(40300)]}}
        first = transaction(); second = copy.deepcopy(first); second['request']['run'] = 2
        historical = [{'kind':'old'}, {'kind':'old'}]
        class Resumed(Checkpoint):
            prior_time = 0
            def __init__(self):
                self.runtime = SimpleNamespace(event_proofs={
                    ('role',1):{'transaction':first,'after_projector':after_projector()},
                    ('role',2):{'transaction':second,'after_projector':after_projector()}},
                    store=SimpleNamespace(heads={'role':SimpleNamespace(count=2)}))
            def restore(self, *_):
                return ({'projector':task.TaskProjector(values),'balances':{},'sources':{}},2)
        cp = Resumed()
        projected = task.project_task_state(values, {'role_transactions':historical+[first,second]},
                                            now=1800000000, checkpoint=cp)
        self.assertEqual(projected.tasks[40300]['progress'],1)
        cp.runtime.event_proofs[('role',2)]['transaction'] = first
        with self.assertRaisesRegex(ValueError,'warchess-transition-proof-invalid'):
            task.project_task_state(values, {'role_transactions':historical+[first,second]},
                                    now=1800000000, checkpoint=cp)


if __name__ == '__main__':
    unittest.main()
