from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
for directory in (ROOT, ROOT / 'tests/network'):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import test_h08_story_replay_rpc as story
from test_h08_seizure_battle import _common_info, _PLAYER_ID, _SCHEMA_PATH, _report_body
from v5_server.business import h08_resource_battle_rpc as rpc
from v5_server.business import h08_resource_battles as domain
from v5_server.business import h07_task_rewards as tasks
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.network.codec import Codec, CodecError
from v5_server.network.battle_report import PrologueReport
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_wire import AppFrame

_ORIGINAL_VALUES = story._values


def values(rows=None):
    result = _ORIGINAL_VALUES(rows)
    result[12009]['user_level'] = 100
    result[23009] = {'total_exp': sum(tasks.USER_LEVEL_EXP)}
    for hero in result[14009]['hero_info_list']:
        hero['hero_base_info']['level'] = 1
    stage_ids = set(domain.rules.STAGES)
    for cfg in domain.rules.STAGES.values():
        stage_ids.update(cfg['pre_need_unlock_id_list'])
    result[25009] = {'daily_battle_list': [{'id': ident, 'clear_times': 1} for ident in sorted(stage_ids)]}
    result[42001] = {'enchantment_battle_list': [28, 2, 23],
                     'free_refreshed_times': 2, 'all_buy_refreshed_times': 0}
    result[15009]['currency_list'].append({'id': 4, 'num': 1000})
    result[15009]['last_fatigue_recover_time'] = story._NOW
    return result


def common(stage=2010105, count=1):
    result = _common_info(stage)
    result.update({'type': domain.rules.STAGES[stage]['battle_type'], 'battle_times': count,
                   'activity_id': 0, 'index': 0, 'battle_vs': 305})
    return result


class ResourceRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def harness(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        with patch.object(story, '_values', side_effect=values):
            harness = story._StoryRpcHarness(Path(directory.name) / 'resource.json', self.codec)
        self.addCleanup(harness.plan._settings_store.close)
        harness.plan._base_balances[4] = 1000
        harness.plan._base_sources[4] = 15009
        return harness

    def decode(self, frames, command):
        return self.codec.decode(f'p{command // 1000}_pb.sc_{command}', next(f.body for f in frames if f.command == command))

    def enter(self, h, stage=2010105, request=None):
        return h.request(54030, request or {'common_info': common(stage), 'is_restarted_battle': 0})

    def attach(self, h, outcome=1):
        session = h.plan._battle_sessions.current()
        peer = ('resource-test', 1)
        h.plan._battle_sessions.ready(peer, _PLAYER_ID, session.battle_id)
        h.plan._battle_sessions.accept_report(peer, PrologueReport(
            session.battle_id, _PLAYER_ID, outcome, 45000, (24,), (0,), 0))
        return session

    def sweep(self, h, stage=2010305, count=3, *, chapter=None):
        return h.request(54038, {'common_info': common(stage, count),
                                'chapter_id': rpc.SWEEP_CHAPTERS[stage] if chapter is None else chapter})

    def test_hero_experience_shared_copy_and_failure_are_isolated(self):
        own = values()[14009]
        hero_id = own['hero_info_list'][0]['hero_base_info']['id']
        own['opaque'] = {'nested': [1]}
        before = deepcopy(own)
        public = domain._hero_exp(own, [hero_id], 1)
        shared = domain._hero_exp(own, [hero_id], 1, shared=True)
        self.assertEqual(public, shared)
        self.assertEqual(own, before)
        self.assertIs(shared['opaque'], own['opaque'])
        self.assertIsNot(shared['hero_info_list'][0]['hero_base_info'],
                         own['hero_info_list'][0]['hero_base_info'])
        public['opaque']['nested'].append(2)
        self.assertEqual(own, before)
        with self.assertRaises(ValueError):
            domain._hero_exp(own, [hero_id, 999999999], 1, shared=True)
        self.assertEqual(own, before)

    def test_entry_issues_owned_resource_without_seed_or_save(self):
        h = self.harness()
        before = h.plan._settings_store.snapshot()
        with patch.object(domain.secrets, 'token_hex', side_effect=AssertionError('entry drew seed')):
            frames = self.enter(h)
        self.assertEqual([f.command for f in frames], [54031, 54003, 54007])
        self.assertEqual(h.plan._battle_sessions.current().mode, 'resource')
        self.assertEqual(h.plan._settings_store.snapshot(), before)

    def test_success_projects_once_and_retry_reuses_result(self):
        h = self.harness()
        self.enter(h)
        session = self.attach(h)
        before = h.plan._settings_store.snapshot()
        frames = h.settle(session.battle_id)
        result = self.decode(frames, 54033)
        self.assertEqual(result['result'], 0)
        self.assertEqual(result['battle_result']['clear_times'], 1)
        self.assertEqual(result['battle_result'].get('star_list', []), [])
        self.assertIn(25009, [f.command for f in frames])
        self.assertIn(14007, [f.command for f in frames])
        after = h.plan._settings_store.snapshot()
        self.assertEqual(after['revision'], before['revision'] + 1)
        self.assertEqual([row['kind'] for row in after['role_transactions'][-2:]],
                         ['resource_battle', 'hero_proficiency'])
        self.assertEqual(len(after['role_transactions'][-2]['request']['rng_seed']), 32)
        self.assertEqual(self.decode(frames, 14007)['hero']['clear_times'], 1)
        retried = h.settle(session.battle_id)
        self.assertEqual(self.decode(retried, 54033), result)
        self.assertEqual(h.plan._settings_store.snapshot(), after)

    def test_exit_has_no_ledger_or_resources(self):
        h = self.harness()
        self.enter(h)
        session = self.attach(h, 3)
        before = h.plan._settings_store.snapshot()
        frames = h.settle(session.battle_id)
        result = self.decode(frames, 54033)['battle_result']
        self.assertEqual(result['result'], 3)
        self.assertEqual(result['clear_times'], 0)
        self.assertEqual(result['all_drop_list'][0].get('gain_list', []), [])
        self.assertEqual(h.plan._settings_store.snapshot(), before)

    def test_manual_multiplier_uses_entry_count_for_single_owned_settlement(self):
        for stage in (2010105, 2010305, 2030283):
            with self.subTest(stage=stage):
                h = self.harness()
                request = {'common_info': common(stage, 3), 'is_restarted_battle': 0}
                before = h.plan._settings_store.snapshot()
                self.assertEqual(self.decode(self.enter(h, request=request), 54031)['result'], 0)
                self.assertEqual(h.plan._settings_store.snapshot(), before)
                session = self.attach(h)
                frames = h.settle(session.battle_id)
                result = self.decode(frames, 54033)['battle_result']
                self.assertEqual((result['clear_times'], result['target_times']), (3, 3))
                self.assertEqual([g['battle_times'] for g in result['all_drop_list']], [3, 2, 1])
                state = h.plan._settings_store.snapshot()
                self.assertEqual(state['revision'], before['revision']+1)
                self.assertEqual(state['role_transactions'][-1]['request']['battle_times'], 3)
                self.assertEqual(self.decode(frames, 14007)['hero']['clear_times'], 3)
                _, balances, _ = rpc._state(h.plan, state, h.plan._now())
                self.assertEqual(balances[4], 1000-3*domain.rules.STAGES[stage]['cost'])
                self.assertEqual(self.decode(h.settle(session.battle_id),54033)['battle_result'],result)
                self.assertEqual(h.plan._settings_store.snapshot(),state)

    def test_manual_multiplier_preflights_full_cost_and_quit_awards_nothing(self):
        h = self.harness()
        request = {'common_info': common(2010105, 3), 'is_restarted_battle': 0}
        h.plan._base_balances[4] = 60
        before = h.plan._settings_store.snapshot()
        self.assertEqual(self.decode(self.enter(h,request=request),54031)['result'],2)
        self.assertIsNone(h.plan._battle_sessions.current())
        self.assertEqual(h.plan._settings_store.snapshot(),before)
        h.plan._base_balances[4] = 1000
        self.assertEqual(self.decode(self.enter(h,request=request),54031)['result'],0)
        session = self.attach(h,3)
        result = self.decode(h.settle(session.battle_id),54033)['battle_result']
        self.assertEqual((result['clear_times'],result['target_times']),(0,3))
        self.assertEqual(h.plan._settings_store.snapshot(),before)

    def test_result_before_udp_report_fails_but_keeps_session(self):
        h = self.harness()
        self.enter(h)
        session = h.plan._battle_sessions.current()
        frames = h.settle(session.battle_id)
        self.assertEqual(self.decode(frames, 54033)['result'], 2)
        self.assertIs(h.plan._battle_sessions.current(), session)
        self.assertEqual(h.connection._state, 'initialized')

    def test_batch_sweep_one_cas_and_official_zero_wire_battle_id(self):
        h = self.harness()
        before = h.plan._settings_store.snapshot()
        frames = self.sweep(h)
        result = self.decode(frames, 54039)['battle_result']
        self.assertEqual(result['battle_id'], 0)
        self.assertEqual(result['clear_times'], 3)
        self.assertEqual(result['target_times'], 3)
        self.assertEqual([g['battle_times'] for g in result['all_drop_list']], [3, 2, 1])
        after = h.plan._settings_store.snapshot()
        self.assertEqual(after['revision'], before['revision'] + 1)
        self.assertEqual(after['role_transactions'][-1]['kind'], 'resource_sweep')
        settings = h.plan._settings_store.snapshot()
        after_values, balances, _sources = rpc._state(h.plan, settings, h.plan._now())
        self.assertEqual(balances[4], 910)
        self.assertEqual(balances[40301], sum(g['gain_list'][0]['num'] for g in result['all_drop_list']))
        row = next(r for r in after_values[25009]['daily_battle_list'] if r['id'] == 2010305)
        self.assertEqual(row['clear_times'], 4)

    def test_sweep_has_complete_player_for_client_team_template(self):
        # sc54039's schema makes player_info optional, but the client callback
        # dereferences it before presenting or enabling the result screen.
        h = self.harness()
        response = self.decode(self.sweep(h, count=1), 54039)
        player = response['player_info']
        self.assertEqual(player['player_id'], _PLAYER_ID)
        battle = player['player_battle_info']
        self.assertGreater(battle['level'], 0)
        self.assertEqual([row['hero_base_info']['id'] for row in battle['hero_list']],
                         [row['hero_id'] for row in common(2010305)['hero_list']])
        # All sweep rewards remain associated with a usable team snapshot.
        self.assertEqual(len(response['battle_result']['all_drop_list']), 1)

    def test_sweep_failure_cost_and_wrong_chapter_no_save(self):
        h = self.harness()
        before = h.plan._settings_store.snapshot()
        h.plan._base_balances[4] = 20
        self.assertEqual(self.decode(self.sweep(h), 54039)['result'], 2)
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        h.plan._base_balances[4] = 1000
        self.assertEqual(self.decode(self.sweep(h, chapter=2011), 54039)['result'], 2)
        self.assertEqual(h.plan._settings_store.snapshot(), before)

    def test_sweep_uncleared_target_fails(self):
        h = self.harness()
        for record in h.plan._seed['records']:
            if record['command'] == 25009:
                for row in record['values']['daily_battle_list']:
                    if row['id'] == 2010305:
                        row['clear_times'] = 0
        self.assertEqual(self.decode(self.sweep(h), 54039)['result'], 2)
        self.assertEqual(h.plan._settings_store.snapshot()['role_transactions'], [])

    def test_bad_common_and_unknown_or_unowned_team_fail_without_disconnect(self):
        h = self.harness()
        for field, invalid in [('type', 8), ('activity_id', 1), ('index', 1), ('battle_times', 11)]:
            with self.subTest(field=field):
                request = {'common_info': common(), 'is_restarted_battle': 0}
                request['common_info'][field] = invalid
                self.assertEqual(self.decode(self.enter(h, request=request), 54031)['result'], 2)
        request = {'common_info': common(), 'is_restarted_battle': 0}
        request['common_info']['hero_list'][0]['hero_id'] = 999999
        self.assertEqual(self.decode(self.enter(h, request=request), 54031)['result'], 2)
        self.assertEqual(h.connection._state, 'initialized')
        self.assertEqual(h.plan._settings_store.snapshot()['role_transactions'], [])

    def test_encoding_and_save_failure_are_atomic_and_can_retry(self):
        h = self.harness()
        self.enter(h)
        session = self.attach(h)
        before = h.plan._settings_store.snapshot()
        original = h.plan._codec.encode
        def fail(message, values):
            if message == 'p54_pb.sc_54033' and values.get('result') == 0:
                raise CodecError('synthetic-result-encode-failure')
            return original(message, values)
        with patch.object(h.plan._codec, 'encode', side_effect=fail):
            frames = h.settle(session.battle_id)
        self.assertEqual(self.decode(frames, 54033)['result'], 2)
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        self.assertFalse(session.settled)
        def fail_hero(message, values):
            if message == 'p14_pb.sc_14007':
                raise CodecError('synthetic-hero-encode-failure')
            return original(message, values)
        with patch.object(h.plan._codec, 'encode', side_effect=fail_hero):
            frames = h.settle(session.battle_id)
        self.assertEqual(self.decode(frames, 54033)['result'], 2)
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        self.assertFalse(session.settled)
        with patch.object(h.plan._settings_store, 'commit_role_transactions', side_effect=SettingsStoreError('synthetic-cas')):
            frames = h.settle(session.battle_id)
        self.assertEqual(self.decode(frames, 54033)['result'], 2)
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        self.assertFalse(session.settled)
        self.assertEqual(self.decode(h.settle(session.battle_id), 54033)['result'], 0)

    def test_joint_and_deity_distributions_through_real_codec(self):
        h = self.harness()
        for stage in (2030023, 2010705):
            with self.subTest(stage=stage):
                frames = self.sweep(h, stage, 1)
                result = self.decode(frames, 54039)['battle_result']
                gains = result['all_drop_list'][0]['gain_list']
                if stage == 2030023:
                    self.assertEqual(len(gains), 5)
                else:
                    self.assertIn({'id': 40802, 'num': 3}, gains)
                    self.assertIn({'id': 40803, 'num': 3}, gains)

    def test_resource_udp_uses_generic_report_and_emits_134_ack(self):
        h = self.harness()
        self.enter(h)
        session = h.plan._battle_sessions.current()
        key = ('resource-udp', 1)
        h.plan._battle_sessions.ready(key, _PLAYER_ID, session.battle_id)
        endpoint = BattleEndpoint(h.plan._battle_sessions)
        responses = endpoint._application(key, SimpleNamespace(ready=True), AppFrame(
            1, 132, _report_body(session.battle_id, _PLAYER_ID), 7))
        self.assertIs(type(session.report), PrologueReport)
        self.assertEqual(responses[0], AppFrame(2, 134, b'', 7))
        self.assertEqual(responses[1].opcode, 135)

    def test_same_sweep_frame_index_cannot_award_twice(self):
        h = self.harness()
        frame = h.frame(54038, {'common_info': common(2010305, 3), 'chapter_id': 2013})
        h.connection._handle_extension_rpc(frame)
        after = h.plan._settings_store.snapshot()
        with self.assertRaises(ValueError):
            h.connection._handle_extension_rpc(frame)
        self.assertEqual(h.plan._settings_store.snapshot(), after)

    def test_current_rotation_groups_all_difficulties_and_off_rotation_rejection(self):
        for group in (28,2,23):
            for difficulty in (1,2,3):
                with self.subTest(group=group,difficulty=difficulty):
                    h = self.harness()
                    result=self.decode(self.sweep(h,2030000+group*10+difficulty,1),54039)
                    self.assertEqual(result['result'],0)
        h = self.harness()
        before=h.plan._settings_store.snapshot()
        self.assertEqual(self.decode(self.sweep(h,2030093,1),54039)['result'],2)
        self.assertEqual(self.decode(self.enter(h,2030123),54031)['result'],2)
        self.assertEqual(h.plan._settings_store.snapshot(),before)

    def test_optimized_sweep_reuses_request_state_and_task_notice_matches_reference(self):
        from v5_server.business.h07_task_rewards import task_progress_notifications
        from v5_server.business.h07_gear_rpc import _seed_values
        h = self.harness()
        before = h.plan._settings_store.snapshot()
        original_projection = h.plan._role_projection
        with patch.object(rpc, '_project_state', wraps=rpc._project_state) as state_calls:
            with patch.object(h.plan, '_role_projection', wraps=original_projection) as projections:
                frames = self.sweep(h, count=3)
        self.assertEqual(self.decode(frames,54039)['result'],0)
        self.assertEqual(state_calls.call_count,2)
        self.assertEqual(projections.call_count,2)
        self.assertTrue(all(call.kwargs['provider_commands']==rpc._REQUIRED_PROVIDERS
                            for call in projections.call_args_list))
        expected = task_progress_notifications(_seed_values(h.plan),before,
            h.plan._settings_store.snapshot(),h.plan._now())
        actual = [self.codec.decode('p28_pb.sc_28007',frame.body) for frame in frames if frame.command==28007]
        self.assertEqual(actual,[] if expected is None else [expected[2]])

    def test_followup_request_reads_new_clock_and_current_revision(self):
        h = self.harness()
        first = self.sweep(h,count=1)
        self.assertEqual(self.decode(first,54039)['result'],0)
        prior = h.plan._settings_store.snapshot()
        h.plan._now_value += 1
        second = self.sweep(h,count=1)
        result = self.decode(second,54039)
        self.assertEqual(result['result'],0)
        self.assertEqual(result['battle_result']['timestamp'],h.plan._now())
        notice=self.decode(second,17025)
        self.assertEqual(notice['last_fatigue_recover_time'],h.plan._now())
        final=h.plan._settings_store.snapshot()
        self.assertEqual(final['revision'],prior['revision']+1)
        self.assertEqual(final['role_transactions'][-1]['timestamp'],h.plan._now())

    def test_filtered_render_does_not_skip_invalid_historical_ledger(self):
        h = self.harness()
        original=h.plan._settings_store.snapshot
        baseline=original()
        invalid=deepcopy(baseline)
        invalid['role_transactions'].append({'kind':'unknown-prior-intent','timestamp':h.plan._now(),'target_id':1,'items':[]})
        with patch.object(h.plan._settings_store,'snapshot',return_value=invalid):
            frames=self.sweep(h,count=1)
        self.assertEqual(self.decode(frames,54039)['result'],2)
        self.assertEqual(original(),baseline)


if __name__ == '__main__':
    unittest.main()
