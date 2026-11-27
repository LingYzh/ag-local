"""Typed economic proof tests; no SQL, native client or captured private save."""
from collections import Counter
from copy import deepcopy
import unittest

from v5_server.business import h09_rogueteam_projector as mode
from v5_server.business import h09_rogueteam_receipts as receipts
from v5_server.business import h09_rogueteam_point_rules as points
from v5_server.business import h07_gear_rpc as gear
from tests.network.test_h09_rogueteam_point_rules import _own, _values

SAVE = '11111111-1111-4abc-8def-111111111111'
NOW = 1800000000


def fixture():
    values = _values()
    values[0] = {'fresh_policy_version': 10}
    values[-88] = {'version': 1, 'save_id': SAVE, 'indexed_points': []}
    values[11001] = {'activity_list': [{'activity_id': 1101, 'start_time': 1,
        'stop_time': 0, 'state': 1, 'theme': 0, 'template': 0}]}
    values[15009]['currency_list'].extend([
        {'id': 70, 'num': 2100, 'time_valid': 0},
        {'id': 71, 'num': 204, 'time_valid': 0}])
    balances, sources = {}, {}
    for command, field in ((15009, 'currency_list'), (17009, 'material_list')):
        for row in values[command][field]:
            balances[row['id']], sources[row['id']] = row['num'], command
    return mode.Projector(values), _own(), values, balances, sources


def proof_for(before, action, body, own, values, balances, sources):
    tx = mode.make_intent(before, action, body, NOW, own, values, balances, sources)
    after, next_balances, next_sources = before.preview(tx, own, values, balances, sources)
    # Use the coordinator's actual secondary-provider publication, not a copy
    # of the mode's intended delta, as evidence of the public profile result.
    projectors = {mode.REPLAY_KEY: after}
    gear.accept_provider_updates(mode, after, projectors)
    published = gear.replay_provider_values(values, projectors)
    proof_values = deepcopy(values)
    proof_values.update({
        'rogueteam_before_own': deepcopy(own),
        'rogueteam_before_balances': dict(balances),
        'rogueteam_before_sources': dict(sources),
        'rogueteam_after_own': deepcopy(own),
        'rogueteam_after_balances': dict(next_balances),
        'rogueteam_after_sources': dict(next_sources),
        'rogueteam_after_profile': deepcopy(published.get(32009)),
    })
    proof = {'transaction': deepcopy(tx), 'before_projector': deepcopy(before),
             'after_projector': after, 'values': proof_values}
    return tx, proof, deepcopy(after._effects['items'])


class RogueReceiptProofTests(unittest.TestCase):
    def test_all_sixty_keys_include_save_and_exact_real_reward_rows(self):
        before, own, values, balances, sources = fixture()
        tx, proof, result = proof_for(before, 'point_claim',
            {'point_reward_id_list': list(points.POINT_REWARDS)}, own, values, balances, sources)
        snapshot = deepcopy(proof)
        specs = receipts.receipt_specs(tx, proof, result)
        self.assertEqual(len(specs), 60)
        self.assertEqual(len({tuple(row['key']) for row in specs}), 60)
        aggregate = Counter()
        for spec in specs:
            reward_id = spec['key'][2]
            self.assertEqual(spec['family'], 'rogueteam_point')
            self.assertEqual(spec['key'], [SAVE, 1101, reward_id])
            self.assertEqual(spec['input']['actual_item70_before'], 2100)
            self.assertEqual(spec['result']['items'], [
                {'id': ident, 'num': amount} for ident, amount in points.POINT_REWARDS[reward_id][1]])
            aggregate.update({row['id']: row['num'] for row in spec['result']['items']})
        self.assertEqual(dict(aggregate), {row['id']: row['num'] for row in result})
        self.assertEqual(proof['values']['rogueteam_after_balances'][70], 2100)
        self.assertEqual(proof['values']['rogueteam_after_balances'][71], 204)
        self.assertEqual(proof['after_projector'].__dict__, snapshot['after_projector'].__dict__)
        self.assertEqual(proof['values'], snapshot['values'])
        specs[0]['key'][0] = 'caller mutation'
        self.assertEqual(receipts.receipt_specs(tx, proof, result)[0]['key'][0], SAVE)

    def test_profile_wallet_source_owner_and_state_tampering_cannot_create_receipt(self):
        before, own, values, balances, sources = fixture()
        tx, proof, result = proof_for(before, 'point_claim',
            {'point_reward_id_list': [110140]}, own, values, balances, sources)
        self.assertIn(32009, proof['after_projector']._provider_updates)
        mutations = (
            lambda p: p['values']['rogueteam_after_balances'].__setitem__(1, 1),
            lambda p: p['values']['rogueteam_after_sources'].__setitem__(71, 17009),
            lambda p: p['values']['rogueteam_after_own']['hero_info_list'].append({'forged': 1}),
            lambda p: p['after_projector']._provider_updates.clear(),
            lambda p: p['after_projector']._state['outside'].__setitem__('points', 1),
        )
        for mutate in mutations:
            forged = deepcopy(proof)
            mutate(forged)
            with self.assertRaisesRegex(ValueError, 'rogue-proof-transition-mismatch'):
                receipts.receipt_specs(tx, forged, result)
        with self.assertRaisesRegex(ValueError, 'rogue-proof-transition-mismatch'):
            receipts.receipt_specs(tx, proof, [{'id': 1, 'num': 999}])
        unpublished = deepcopy(proof)
        unpublished['values']['rogueteam_after_profile'] = deepcopy(values[32009])
        with self.assertRaisesRegex(ValueError, 'published-profile-mismatch'):
            receipts.receipt_specs(tx, unpublished, result)
        missing = deepcopy(proof)
        del missing['values']['rogueteam_after_balances']
        with self.assertRaisesRegex(ValueError, 'economic-context-missing'):
            receipts.receipt_specs(tx, missing, result)

    def test_technology_exact_currency_debit_has_no_permanent_reward_key(self):
        before, own, values, balances, sources = fixture()
        tx, proof, result = proof_for(before, 'technology',
            {'template_id': 100001, 'tree_id': 10101}, own, values, balances, sources)
        self.assertEqual(proof['values']['rogueteam_after_balances'][71], 201)
        self.assertEqual(proof['values']['rogueteam_after_sources'][71], 15009)
        self.assertEqual(result, [])
        self.assertEqual(receipts.receipt_specs(tx, proof, result), [])
        forged = deepcopy(proof)
        forged['values']['rogueteam_after_balances'][71] = 204
        with self.assertRaisesRegex(ValueError, 'transition-mismatch'):
            receipts.receipt_specs(tx, forged, result)


if __name__ == '__main__':
    unittest.main()
