"""Encoded, durable boundaries for equipment grants and joint rotation."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
for directory in (ROOT, ROOT / 'tests/network'):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import test_h08_resource_battle_rpc as resource
from v5_server.business import h08_equip_battles as equipment
from v5_server.business import h08_joint_rotation as joint
from v5_server.business import h07_equipment_rules as gear_rules
from v5_server.business.h07_settings_store import SettingsStoreError


def values(rows=None):
    result = resource.values(rows)
    result[42001] = {'free_refreshed_times': 2, 'all_buy_refreshed_times': 0,
                     'enchantment_battle_list': [28, 2, 23]}
    result[43001] = {'equip_suit_id': 80, 'stage_base_id': 2020070,
                     'next_refresh_time': resource.story._NOW + 86400,
                     'insure_list': [{'difficulty': i, 'insure_times': 0} for i in range(1, 6)]}
    result[13057] = {'type_list': []}
    result[13009]['is_init'] = 0
    for row in result[13009]['equip_list']:
        row.update(exp=0, now_break_level=0, is_lock=False, enchant_slot_list=[])
    for hero in result[14009]['hero_info_list']:
        hero.setdefault('equip', [])
    result[25009]['daily_battle_list'].extend(
        {'id': ident, 'clear_times': 1} for ident in sorted(equipment.rules.STAGES))
    result[15009]['currency_list'].append({'id': 1, 'num': 1000})
    return result


def common(stage, count=1):
    row = resource._common_info(stage)
    row.update(type=9 if stage in equipment.rules.STAGES else 8, battle_times=count,
               activity_id=0, index=0, battle_vs=305)
    return row


class RandomBattleRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        resource.ResourceRpcTests.setUpClass()
        cls.codec = resource.ResourceRpcTests.codec

    def harness(self, path=None):
        if path is None:
            directory = tempfile.TemporaryDirectory()
            self.addCleanup(directory.cleanup)
            path = Path(directory.name) / 'random.json'
        with patch.object(resource.story, '_values', side_effect=values):
            h = resource.story._StoryRpcHarness(path, self.codec)
        self.addCleanup(h.plan._settings_store.close)
        h.plan._base_balances.update({4: 1000, 1: 1000})
        h.plan._base_sources.update({4: 15009, 1: 15009})
        h.path = path
        return h

    def decode(self, frames, command):
        return self.codec.decode(f'p{command // 1000}_pb.sc_{command}',
                                 next(frame.body for frame in frames if frame.command == command))

    def state(self, h):
        return resource.rpc._state(h.plan, h.plan._settings_store.snapshot(), h.plan._now())

    def sweep(self, h, stage, count=1):
        return h.request(54038, {'common_info': common(stage, count),
                                'chapter_id': resource.rpc.SWEEP_CHAPTERS[stage]})

    def test_equipment_sweep_grants_mutable_owned_ids_and_cold_restores(self):
        h = self.harness()
        before = h.plan._settings_store.snapshot()
        frames = self.sweep(h, 2020071, 3)
        self.assertEqual(self.decode(frames, 54039)['result'], 0)
        self.assertIn('player_info', self.decode(frames, 54039))
        self.assertLess([f.command for f in frames].index(43001), [f.command for f in frames].index(54039))
        current, _, _ = self.state(h)
        gained = [r for r in current[13009]['equip_list'] if r['equip_id'] > 9001]
        self.assertTrue(gained)
        pushes = [self.codec.decode('p17_pb.sc_17023', f.body) for f in frames if f.command == 17023]
        self.assertEqual({r['equip_id'] for p in pushes for r in p.get('equip_list', [])},
                         {r['equip_id'] for r in gained})
        uid = gained[0]['equip_id']
        self.assertEqual(self.decode(h.request(13016, {'equip_id': uid, 'is_lock': 1}), 13017)['result'], 0)
        saved = h.plan._settings_store.snapshot()
        self.assertEqual(saved['revision'], before['revision'] + 2)
        self.assertEqual(saved['role_transactions'][:len(before['role_transactions'])], before['role_transactions'])
        expected = self.state(h)
        h.plan._settings_store.close()
        cold = self.harness(h.path)
        self.assertEqual(self.state(cold), expected)
        self.assertEqual(cold.plan._settings_store.snapshot(), saved)

    def test_five_star_pity_and_auto_decompose_are_pushed_before_result(self):
        h = self.harness()
        for record in h.plan._seed['records']:
            if record['command'] == 43001:
                record['values']['insure_list'][-1]['insure_times'] = 4
        self.assertEqual(self.decode(h.request(13054, {'type': 2, 'sign': 1}), 13055)['result'], 0)
        frames = self.sweep(h, 2020075, 3)
        self.assertEqual(self.decode(frames, 54039)['result'], 0)
        current, _, _ = self.state(h)
        gained = [r for r in current[13009]['equip_list'] if r['equip_id'] > 9001]
        self.assertTrue(gained)
        for row in gained:
            self.assertEqual(gear_rules.PREFABS[row['prefab_id']]['star'], 5)
            self.assertEqual([slot['id'] for slot in row['enchant_slot_list']], [1, 2])
        for command in (17023, 43001):
            self.assertLess([f.command for f in frames].index(command), [f.command for f in frames].index(54039))

    def test_joint_native_push_returns_state_without_advancing_rpc_or_save(self):
        h = self.harness()
        indexed = h.request(42002, {})
        before = h.plan._settings_store.snapshot()
        last = h.connection._last_request_index
        push = replace(h.frame(42002, {}), index=0)
        for _ in range(2):
            frames = h.connection._handle_extension_rpc(push)
            self.assertEqual([(f.command, f.index) for f in frames], [(42001, 0)])
            self.assertEqual(self.decode(frames, 42001), self.decode(indexed, 42001))
        self.assertEqual(h.connection._last_request_index, last)
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        self.assertEqual(self.decode(h.request(42004, {'refresh_type': 1}), 42005)['result'], 0)

    def test_joint_refresh_and_completion_change_only_the_appropriate_slots(self):
        h = self.harness()
        initial = self.state(h)[0][42001]
        frames = h.request(42004, {'refresh_type': 1})
        reply = self.decode(frames, 42005)
        self.assertEqual(reply['result'], 0)
        self.assertNotIn(42001, [f.command for f in frames])
        # sc42005's client callback decrements/increments its local counter.
        # A post-counter sc42001 before it would apply the change twice.
        self.assertEqual(self.decode(h.request(42002, {}), 42001)['free_refreshed_times'], 1)
        current, balances, _ = self.state(h)
        self.assertEqual(current[42001]['free_refreshed_times'], 1)
        self.assertEqual(balances[1], 1000)
        rotation = current[42001]['enchantment_battle_list']
        self.assertEqual(sum(a != b for a, b in zip(initial['enchantment_battle_list'], rotation)), 2)
        stage = 2030000 + rotation[0] * 10 + 3
        frames = self.sweep(h, stage, 3)
        self.assertEqual(self.decode(frames, 54039)['result'], 0)
        after = self.state(h)[0][42001]
        self.assertNotIn(rotation[0], after['enchantment_battle_list'])
        self.assertEqual(after['enchantment_battle_list'][1:], rotation[1:])
        self.assertEqual(after['free_refreshed_times'], 1)
        self.assertLess([f.command for f in frames].index(42001), [f.command for f in frames].index(54039))
        self.assertEqual(self.decode(h.request(42004, {'refresh_type': 2}), 42005)['result'], 0)
        current, balances, _ = self.state(h)
        self.assertEqual(balances[1], 990)
        self.assertEqual(current[42001]['all_buy_refreshed_times'], 1)
        expected = self.state(h)
        h.plan._settings_store.close()
        self.assertEqual(self.state(self.harness(h.path)), expected)

    def test_refresh_exhaustion_resync_keeps_connection_and_does_not_write(self):
        h = self.harness()
        for _ in range(2):
            self.assertEqual(self.decode(h.request(42004, {'refresh_type': 1}), 42005)['result'], 0)
        before = h.plan._settings_store.snapshot()
        self.assertEqual(self.decode(h.request(42004, {'refresh_type': 1}), 42005)['result'], 2)
        self.assertEqual(self.decode(h.request(42002, {}), 42001)['free_refreshed_times'], 0)
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        self.assertEqual(h.connection._state, 'initialized')

    def test_official_equipment_wire_type_9_and_legacy_type_3_rejection(self):
        # Public fields copied from actual decoded cs54030/cs54038 records,
        # rather than deriving the protocol type from the implementation.
        for sweep, stage in ((False, 2020055), (True, 2020051)):
            with self.subTest(sweep=sweep):
                h = self.harness()
                wire = {'type': 9, 'dest': stage, 'battle_times': 1,
                        'index': 0, 'activity_id': 0, 'battle_vs': 305}
                wire.update({key: value for key, value in common(stage).items() if key not in wire})
                request = {'common_info': wire}
                request.update({'chapter_id': 202} if sweep else {'is_restarted_battle': 0})
                command, response = (54038, 54039) if sweep else (54030, 54031)
                before = h.plan._settings_store.snapshot()
                wrong = deepcopy(request)
                wrong['common_info']['type'] = 3
                self.assertEqual(self.decode(h.request(command, wrong), response)['result'], 2)
                self.assertEqual(h.plan._settings_store.snapshot(), before)
                frames = h.request(command, request)
                self.assertEqual(self.decode(frames, response)['result'], 0)
                if not sweep:
                    session = resource.ResourceRpcTests.attach(self, h)
                    self.assertEqual(self.decode(h.settle(session.battle_id), 54033)['result'], 0)

    def test_manual_equipment_multiplier_retry_and_failures_are_atomic(self):
        h = self.harness()
        request = {'common_info': common(2020075, 3), 'is_restarted_battle': 0}
        self.assertEqual(self.decode(h.request(54030, request), 54031)['result'], 0)
        session = resource.ResourceRpcTests.attach(self, h)
        before = h.plan._settings_store.snapshot()
        original = h.plan._codec.encode
        def fail(message, value):
            if message == 'p54_pb.sc_54033' and value.get('result') == 0:
                raise resource.CodecError('test-encode-failure')
            return original(message, value)
        with patch.object(h.plan._codec, 'encode', side_effect=fail):
            self.assertEqual(self.decode(h.settle(session.battle_id), 54033)['result'], 2)
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        # This battle records both equipment and proficiency, so the store
        # commits the pair through its batch transaction entry point.
        with patch.object(h.plan._settings_store, 'commit_role_transactions',
                          side_effect=SettingsStoreError('test-save-failure')) as commit_batch:
            self.assertEqual(self.decode(h.settle(session.battle_id), 54033)['result'], 2)
        commit_batch.assert_called_once()
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        result = self.decode(h.settle(session.battle_id), 54033)
        self.assertEqual(result['result'], 0)
        self.assertEqual(result['battle_result']['clear_times'], 3)
        saved = h.plan._settings_store.snapshot()
        self.assertEqual(self.decode(h.settle(session.battle_id), 54033), result)
        self.assertEqual(h.plan._settings_store.snapshot(), saved)

    def test_consumed_highest_drop_id_is_not_reused_after_cold_restore(self):
        h = self.harness()
        h.plan._base_balances[2] = 100000
        h.plan._base_sources[2] = 15009
        self.assertEqual(self.decode(self.sweep(h, 2020071, 3), 54039)['result'], 0)
        current = self.state(h)[0]
        new = sorted(r['equip_id'] for r in current[13009]['equip_list'] if r['equip_id'] > 9001)
        target, donor = new[0], new[-1]
        self.assertEqual(self.decode(h.request(13014, {'equip_id': target,
            'equip_list': [donor], 'mat_list': []}), 13015)['result'], 0)
        self.assertNotIn(donor, {r['equip_id'] for r in self.state(h)[0][13009]['equip_list']})
        h.plan._settings_store.close()
        cold = self.harness(h.path)
        cold.plan._base_balances[2] = 100000
        cold.plan._base_sources[2] = 15009
        self.assertEqual(self.decode(self.sweep(cold, 2020071, 1), 54039)['result'], 0)
        acquired = cold.plan._settings_store.snapshot()['role_transactions'][-1]['request']['new_equip_ids']
        self.assertEqual(acquired[0], donor + 1)
        before = cold.plan._settings_store.snapshot()
        forged = deepcopy(before['role_transactions'][-1])
        forged['request']['new_equip_ids'] = [donor]
        with self.assertRaises(SettingsStoreError):
            cold.plan._settings_store.commit_role_transaction(forged, expected_revision=before['revision'])
        self.assertEqual(cold.plan._settings_store.snapshot(), before)


if __name__ == '__main__':
    unittest.main()
