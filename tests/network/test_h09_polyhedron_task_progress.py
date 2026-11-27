"""Typed Polyhedron task evidence and replay boundaries; synthetic only."""
from copy import deepcopy
import random
from types import SimpleNamespace
import unittest
from unittest.mock import patch

# Keep the support TestCase under a module alias. unittest only collects classes
# exposed directly in this module, while its real transition fixture remains
# the source of all Projector proofs below.
from tests.network import test_h09_polyhedron_projector as poly_support
from v5_server.business import h07_task_rewards as task
from v5_server.business import h09_polyhedron_rules as mode_rules
from v5_server.business import h09_polyhedron_task_rules as task_rules

NOW = poly_support.NOW


def task_row(ident, progress=0, complete=0, expires=0):
    return {'id': ident, 'progress': progress, 'complete_flag': complete,
            'expired_timestamp': expires}


def task_values(rows):
    return {28001: {'assignment_list': rows}}


def new_mode_fixture():
    fixture = poly_support.PolyhedronProjectionTests(
        'test_natural_route_wallets_replay_cold_and_weekly_dedupe')
    fixture.setUpClass()
    fixture.setUp()
    return fixture


def run_abandon(fixture):
    fixture.start()
    return fixture.proved('abandon', {})


def natural_full_clear(fixture, difficulty):
    fixture.apply('start', {'hero_id_list': [1084], 'beacon_id_list': [],
                            'difficulty': difficulty})
    steps = 0
    settled = None
    while fixture.projector._state['run']['state'] == 2:
        steps += 1
        if steps > 160:
            raise AssertionError('natural Polyhedron route did not settle')
        run = fixture.projector._state['run']
        kind = run['pending']['kind']
        bid = 300 + steps
        if kind != 'battle' and run['latest'] is None:
            fixture.apply('battle_enter', {'run_id': run['run_id'],
                'node': run['node'], 'stage': run['stage']['stage_id'],
                'attempt': run['attempt'] + 1, 'bid': bid})
        proof_result = None
        if kind == 'battle':
            battle_body = fixture.battle(bid)
            proof_result = fixture.proved('battle_result', battle_body)
        elif kind == 'reward':
            proof_result = fixture.proved('reward', {'index': 1})
        elif kind == 'gate':
            fixture.apply('gate', {'index': 2 if run['tier'] in (1001, 1002) else 1})
        elif kind == 'recruit':
            fixture.apply('recruit', {'hero_id': run['stage']['params'][2]})
        elif kind == 'shop':
            action = ('shop_buy' if run['stage']['shop']['item_list'][0]['is_available']
                      else 'gate')
            fixture.apply(action, {'index': 1})
        else:
            raise AssertionError(f'unexpected Polyhedron route node: {kind}')
        if proof_result is not None:
            tx, proof, items = proof_result
            receipts = proof['after_projector']._effects['receipts']
            if (len(receipts) == 1 and receipts[0][0] == 'polyhedron_run'):
                settled = (tx, proof, items)
    if settled is None:
        raise AssertionError('natural Polyhedron route produced no run settlement proof')
    tx, proof, items = settled
    after = proof['after_projector']
    if after._state['run']['tier'] != 3010 or not after._state['run']['settled']:
        raise AssertionError('settlement proof is not the natural final-tier clear')
    return steps, tx, proof, items


class StrictCheckpoint:
    strict = True

    def __init__(self, proofs, head):
        self.runtime = SimpleNamespace(event_proofs=proofs,
            store=SimpleNamespace(heads={'role': SimpleNamespace(count=head)}))

    def restore(self, *_args):
        return None

    def remember(self, *_args):
        pass


class PolyhedronTaskProgressTests(unittest.TestCase):
    def test_participation_is_settlement_only_and_capped_per_task(self):
        fixture = new_mode_fixture()
        projector = task.TaskProjector(task_values([
            task_row(40316), task_row(100007), task_row(40409),
            task_row(40504), task_row(81002)]))

        tx, proof, _items = fixture.proved('start', {'hero_id_list': [1084],
            'beacon_id_list': [], 'difficulty': 1})
        self.assertEqual(projector.observe_polyhedron_transition(tx, proof), [])
        self.assertEqual((projector.tasks[40316]['progress'],
                          projector.tasks[100007]['progress']), (0, 0))

        battle_body = fixture.battle(301)
        tx, proof, _items = fixture.proved('battle_result', battle_body)
        self.assertEqual(proof['after_projector']._effects['receipts'], [])
        self.assertEqual(projector.observe_polyhedron_transition(tx, proof), [])
        self.assertEqual((projector.tasks[40316]['progress'],
                          projector.tasks[100007]['progress']), (0, 0))

        tx, proof, _items = fixture.proved('abandon', {})
        self.assertEqual(proof['after_projector']._effects['receipts'],
                         [['polyhedron_run', 1]])
        first = projector.observe_polyhedron_transition(tx, proof)
        self.assertEqual({row['id']: row['progress'] for row in first},
                         {40316: 1, 100007: 1})
        self.assertEqual(projector.observe_polyhedron_transition(tx, proof), [])

        # A genuinely new run has a new typed settlement receipt, but these
        # supported AssignmentCfg task rows are need=1 and remain capped.
        fixture.apply('reset', {})
        tx2, proof2, _items = run_abandon(fixture)
        self.assertEqual(proof2['after_projector']._effects['receipts'],
                         [['polyhedron_run', 2]])
        self.assertEqual(projector.observe_polyhedron_transition(tx2, proof2), [])
        self.assertEqual((projector.tasks[40316]['progress'],
                          projector.tasks[100007]['progress']), (1, 1))
        with self.assertRaisesRegex(ValueError, 'polyhedron-transition-proof-required'):
            task.TaskProjector(task_values([task_row(100007)])).observe_transaction(tx2)

    def test_full_clear_difficulty_threshold_and_existing_task_eligibility(self):
        fixture = new_mode_fixture()
        projector = task.TaskProjector(task_values([
            task_row(40316, progress=1, complete=1),
            task_row(100007, expires=NOW - 1),
            task_row(40409), task_row(40504), task_row(81002),
            task_row(172198), task_row(154005)]))

        steps, tx1, proof1, _items = natural_full_clear(fixture, 1)
        self.assertGreater(steps, 40)
        self.assertIn(tx1['request']['intent']['action'], ('battle_result', 'reward'))
        self.assertEqual(task_rules.transition_progress(tx1, proof1).get(40409), 1)
        self.assertNotIn(40504, task_rules.transition_progress(tx1, proof1))
        changes1 = projector.observe_polyhedron_transition(tx1, proof1)
        self.assertEqual({row['id']: row['progress'] for row in changes1},
                         {40409: 1, 81002: 1, 172198: 6})
        self.assertEqual(projector.tasks[40316]['progress'], 1)
        self.assertEqual(projector.tasks[100007]['progress'], 0)
        self.assertEqual(projector.tasks[40504]['progress'], 0)
        self.assertEqual(projector.tasks[172198]['complete_flag'], 0)
        self.assertEqual(projector.tasks[154005]['progress'], 0)
        self.assertNotIn(172199, projector.tasks)

        # Difficulty 2 is unlocked by the real difficulty-1 full clear above.
        fixture.apply('reset', {})
        steps2, tx2, proof2, _items = natural_full_clear(fixture, 2)
        self.assertGreater(steps2, 40)
        progress2 = task_rules.transition_progress(tx2, proof2)
        self.assertEqual(progress2.get(40409), 1)
        self.assertEqual(progress2.get(40504), 1)
        changes2 = projector.observe_polyhedron_transition(tx2, proof2)
        self.assertIn({'id': 40504, 'progress': 1, 'complete_flag': 0,
                       'expired_timestamp': 0}, changes2)
        self.assertEqual(projector.tasks[40504]['progress'], 1)

        # The actual task notification shape stays encodable by the pinned
        # network codec for sc_28007.
        codec = poly_support.PolyhedronProjectionTests.codec
        payload = {'progress_list': changes2}
        encoded = codec.encode('p28_pb.sc_28007', payload)
        self.assertEqual(codec.decode('p28_pb.sc_28007', encoded), payload)

    def test_terminal_and_policy_offset_thresholds_use_settled_wallet_state(self):
        fixture = new_mode_fixture()
        final = None
        observed = []
        for index in range(5):
            if index:
                fixture.apply('reset', {})
            tx, proof, items = run_abandon(fixture)
            final = (tx, proof, items)
            progress = task_rules.transition_progress(tx, proof)
            observed.append(progress)
            if index == 3:
                self.assertNotIn(154005, progress)
        tx, proof, _items = final
        state = proof['after_projector']._state
        self.assertEqual(state['exp45'], 300)
        self.assertEqual(state['terminal_exp'], 400)
        expected_terminal = mode_rules.terminal_level(state['terminal_exp'])['id']
        expected_offsets = sum(state['exp45'] >= threshold
                               for threshold in mode_rules.POLICY_EXP)
        self.assertEqual(expected_offsets, 5)
        for ident, row in task_rules.TASKS.items():
            if row['condition'] == 425:
                self.assertEqual(observed[-1][ident], expected_terminal)
        self.assertEqual(observed[-1][154005], 1)

        # Proof generation is a fixed read: no RNG and no mutation of either
        # replay endpoint, the transaction, or values.
        snapshots = (deepcopy(tx), deepcopy(proof['transaction']),
            deepcopy(proof['before_projector'].__dict__),
            deepcopy(proof['after_projector'].__dict__), deepcopy(proof['values']))
        with patch.object(random, 'SystemRandom', side_effect=AssertionError('task replay RNG')):
            one = task_rules.transition_progress(tx, proof)
            two = task_rules.transition_progress(tx, proof)
        self.assertEqual(one, two)
        self.assertEqual(tx, snapshots[0])
        self.assertEqual(proof['transaction'], snapshots[1])
        self.assertEqual(proof['before_projector'].__dict__, snapshots[2])
        self.assertEqual(proof['after_projector'].__dict__, snapshots[3])
        self.assertEqual(proof['values'], snapshots[4])

    def test_tampering_and_strict_checkpoint_relative_one_based_proof(self):
        fixture = new_mode_fixture()
        fixture.start()
        battle_body = fixture.battle(302)
        tx, proof, _items = fixture.proved('battle_result', battle_body)
        tampered = deepcopy(tx)
        tampered['request']['intent']['body']['attempt'] = True
        with self.assertRaises(ValueError):
            task_rules.transition_progress(tampered, proof)

        _abandon_tx, abandon_proof, _items = fixture.proved('abandon', {})
        forged_after = deepcopy(abandon_proof)
        forged_after['after_projector']._state['terminal_exp'] += 1
        with self.assertRaisesRegex(ValueError, 'polyhedron-proof-transition-mismatch'):
            task_rules.transition_progress(_abandon_tx, forged_after)

        values = task_values([task_row(40316)])
        # Two real training intents precede the window whose proof is indexed from one.
        history = [
            {'kind': 'idol_train', 'timestamp': NOW - 2 + i, 'target_id': 1084, 'items': [],
             'request': {'hero_id': 1084, 'attribute_index': 1, 'prior_fatigue': 100 - i * 20,
                         'prior_attribute': 240 + i * 20, 'gain': 20, 'version': 1,
                         'camp_match': 0, 'prior_use_times': i}}
            for i in range(2)
        ] + [_abandon_tx]
        cp = StrictCheckpoint({('role', 1): abandon_proof}, head=2)
        projected = task.project_task_state(values,
            {'role_transactions': history}, NOW, checkpoint=cp)
        self.assertEqual(projected.tasks[40316]['progress'], 1)

        missing = StrictCheckpoint({}, head=2)
        with self.assertRaisesRegex(ValueError, 'polyhedron-task-proof-invalid'):
            task.project_task_state(values, {'role_transactions': history}, NOW,
                                    checkpoint=missing)
        wrong_binding = deepcopy(abandon_proof)
        wrong_binding['transaction']['timestamp'] += 1
        with self.assertRaises(ValueError):
            task.project_task_state(values, {'role_transactions': history}, NOW,
                checkpoint=StrictCheckpoint({('role', 1): wrong_binding}, head=2))
        wrong_ordinal = StrictCheckpoint({('role', 3): abandon_proof}, head=2)
        with self.assertRaisesRegex(ValueError, 'polyhedron-task-proof-invalid'):
            task.project_task_state(values, {'role_transactions': history}, NOW,
                                    checkpoint=wrong_ordinal)


if __name__ == '__main__':
    unittest.main()
