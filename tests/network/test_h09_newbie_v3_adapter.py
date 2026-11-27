from copy import deepcopy
import json
from types import SimpleNamespace
import unittest

from v5_server.business import h09_newbie_v3_adapter as adapter
from v5_server.business import h09_newbie_v3_data as data
from v5_server.business import h09_newbie_v3_tasks as tasks


class _TaskRows(dict):
    def __iter__(self):
        raise AssertionError('lifetime task iteration is forbidden')

    def items(self):
        raise AssertionError('lifetime task iteration is forbidden')


class _Receipts:
    save_id = 'b2682f0d-8899-4dfd-a332-e3256a399beb'

    def __init__(self):
        self.rows, self.lookups = {}, []

    def receipts_by_key(self, keys):
        found = {}
        for key in keys:
            parts = json.loads(key)
            self.lookups.append(parts)
            if tuple(parts) in self.rows:
                found[key] = deepcopy(self.rows[tuple(parts)])
        return found


class ModernAdapterContextTests(unittest.TestCase):
    def test_battle_notification_uses_accepted_provider_without_changing_legacy(self):
        dormant = {'version_id': 3, 'trigger_time': 0}
        active = {'version_id': 3, 'trigger_time': 1790000007}
        notes = adapter.transition_notifications({59011: dormant}, {59011: active})
        self.assertEqual(notes, [(59011, 'p59_pb.sc_59011', active)])
        notes[0][2]['trigger_time'] = 0
        self.assertEqual(active['trigger_time'], 1790000007)
        self.assertEqual(adapter.transition_notifications({59011: active}, {59011: active}), [])
        self.assertEqual(adapter.transition_notifications({59001: {}}, {59001: {}}), [])
        self.assertEqual(adapter.transition_notifications({}, {59011: {'version_id': True}}), [])

    def make(self):
        store = _Receipts()
        plan = SimpleNamespace(_seed={'records': [
            {'command': 12009, 'values': {'user_level': 1}},
            {'command': 59011, 'values': {'version_id': 3}}]})
        runtime = SimpleNamespace(store=store, plan=plan)
        owner = SimpleNamespace(tasks=_TaskRows(), user_level=20)
        return runtime, owner

    def row(self, ident, complete):
        return {'id': ident, 'progress': tasks.TASK_RULES[ident][1],
                'complete_flag': complete, 'expired_timestamp': 0}

    def test_exact26_permanent_lookups_and_claimed_not_ready_context(self):
        runtime, owner = self.make()
        a, b = data.MAIN_TASK_IDS[:2]
        owner.tasks[a], owner.tasks[b] = self.row(a, 1), self.row(b, 0)
        owner.tasks[110001] = self.row(110001, 1)
        before = deepcopy(dict(owner.tasks))
        result = adapter.context_for_owner(runtime, owner)
        self.assertEqual(len(runtime.store.lookups), 26)
        self.assertEqual(len({tuple(key) for key in runtime.store.lookups}), 26)
        self.assertTrue(all(key[1] == runtime.store.save_id for key in runtime.store.lookups))
        self.assertEqual(result['main_claimed_ids'], [a])
        self.assertEqual(result['curriculum_claimed_ids'], [a])
        self.assertEqual(result['offer_claimed_ids'], [110001])
        self.assertEqual(result['user_level'], 20)
        self.assertEqual(dict(owner.tasks), before)

    def test_sign_index_accepts_actual_first_or_duplicate_reward_only(self):
        runtime, owner = self.make()
        key = ('newbie-v3-sign-v1', runtime.store.save_id, 1)
        for rewards in adapter._receipt_results('newbie_v3_sign', 1):
            runtime.store.rows[key] = {'family': 'newbie_v3_sign', 'result': {'items': rewards}}
            self.assertEqual(adapter.context_for_owner(runtime, owner)['receipt_signs'], [1])
        runtime.store.rows[key] = {'family': 'newbie_v3_sign',
                                   'result': {'items': [{'id': 2, 'num': 999}]}}
        with self.assertRaisesRegex(ValueError, 'receipt-rewards-invalid'):
            adapter.context_for_owner(runtime, owner)
        runtime.store.rows[key] = {'family': 'newbie_v3_level',
                                   'result': {'items': data.get_sign_reward(1)}}
        with self.assertRaises(ValueError):
            adapter.context_for_owner(runtime, owner)

    def test_reconstruction_activation_can_explicitly_avoid_future_index(self):
        runtime, owner = self.make()
        result = adapter.context_for_owner(runtime, owner, activation_stage=1030007, receipts=False)
        self.assertEqual(runtime.store.lookups, [])
        self.assertEqual(result['activation_stage'], 1030007)
        self.assertEqual(result['receipt_signs'], [])
        for kwargs in ({'receipts': 1}, {'activation_stage': True}, {'activation_stage': 1030006}):
            with self.assertRaises(ValueError):
                adapter.context_for_owner(runtime, owner, **kwargs)


if __name__ == '__main__':
    unittest.main()
