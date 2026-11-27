"""Actual task events on an untouched generated V11 disposable SQLite save.

Game days and successful client packets are synthetic test input. Progress,
inventory, receipts and projector state are never seeded or edited.
"""
from copy import deepcopy
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h07_account_snapshot as account
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.network.codec import CodecError
from v5_server.network.framing import FramingError

from tests.network.test_h09_newbie_v3_sql import (
    _ModernSqlFixture, _modern_factory_namespace, _NOW, _QA_DIR,
)


class ModernCourseProgressSqlTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=_QA_DIR, prefix='newbie-progress-')
        self.addCleanup(self.temp.cleanup)
        namespace = _modern_factory_namespace(Path(self.temp.name), _NOW)
        self.namespace = namespace
        self.addCleanup(setattr, namespace['auth'], 'NOW', namespace['previous_auth_now'])
        self.fx = _ModernSqlFixture(namespace)
        self.addCleanup(self.fx.close)

    def assert_owners(self):
        summary = self.fx.state_summary()
        self.assertEqual(summary['role_tasks'], summary['published_tasks'])
        return summary

    def test_actual_dream_six_star_claim_counts_claim_once_and_survives_cold_restore(self):
        from itertools import count
        from tests.network.test_h09_dream_normal_sql import DreamNormalSqlTests
        fx = self.fx
        fx.open()
        helper = DreamNormalSqlTests(methodName='runTest')
        helper.fx = fx
        helper._battle_ids = count(2 ** 40)
        helper._attach_battle_runtime()
        helper._select(3)
        group = helper._normal_state()['rosters']['3'][0]
        for ordinal in (0, 1):
            session, _ = helper._enter(helper._stage(group, ordinal), [1084])
            key, peer = helper._udp_ready(session)
            helper._udp_report(session, key=key, peer=peer, elapsed_ms=1000)
            response, _ = helper._settle(session)
            self.assertEqual(response['result'], 0)
        ready = self.assert_owners()
        self.assertEqual(ready['role_tasks'][160195]['progress'], 0)
        response, frames, _ = helper._claim(6)
        self.assertEqual(response['result'], 0)
        self.assertIn(28007, [row.command for row in frames])
        accepted = self.assert_owners()
        self.assertEqual(accepted['role_tasks'][160195]['progress'], 1)
        self.assertEqual(accepted['role_tasks'][160195]['complete_flag'], 0)
        self.assertEqual(accepted['own'], ready['own'])
        duplicate, _, _ = helper._claim(6)
        self.assertEqual(duplicate['result'], 2)
        self.assertEqual(fx.state_summary(), accepted)
        fx.cold()
        self.assertEqual(fx.state_summary(), accepted)

    def test_native_recommend_and_voice_actions_update_only_existing_tasks_once(self):
        fx = self.fx
        fx.open()
        original = fx.state_summary()
        for command, task_id in ((32042, 160185), (32044, 160212)):
            before = fx.state_summary()
            response, frames, _ = fx.call(command, {'role_id': 1084})
            self.assertEqual(response['result'], 0)
            self.assertIn(28007, [row.command for row in frames])
            summary = self.assert_owners()
            self.assertEqual(summary['role_tasks'][task_id]['progress'], 1)
            self.assertEqual(summary['role_tasks'][task_id]['complete_flag'], 0)
            for field in ('own', 'profile', 'servants', 'receipts'):
                self.assertEqual(summary[field], before[field])
            duplicate, _, _ = fx.call(command, {'role_id': 1084})
            self.assertEqual(duplicate, {'result': 0})
            self.assertEqual(fx.state_summary(), summary)
        refused, _, _ = fx.call(28010, {'id': 160185})
        self.assertNotEqual(refused['result'], 0)  # phase4 cannot be claimed on day1
        stable = fx.state_summary()
        fx.cold()
        self.assertEqual(fx.state_summary(), stable)
        self.assertEqual(stable['frontier']['role'], original['frontier']['role'] + 2)
        rejected, _, _ = fx.call(32042, {'role_id': 999999})
        self.assertEqual(rejected['result'], 2)
        self.assertEqual(fx.state_summary(), stable)

    def test_actual_poster_change_updates_task_in_the_original_settings_cas(self):
        fx = self.fx
        fx.open()
        original = self.assert_owners()
        previous = original['profile']['poster_girl']
        response, frames, _ = fx.call(32016, {'poster_girl': previous})
        self.assertEqual(response['result'], 0)
        self.assertNotIn(28007, [row.command for row in frames])
        same = self.assert_owners()
        self.assertEqual(same['role_tasks'][160199]['progress'], 0)
        selected = next(ident for ident in (1084, 1039, 1148) if ident != previous)
        response, frames, _ = fx.call(32016, {'poster_girl': selected})
        self.assertEqual(response['result'], 0)
        self.assertIn(28007, [row.command for row in frames])
        accepted = self.assert_owners()
        self.assertEqual(accepted['role_tasks'][160199]['progress'], 1)
        self.assertEqual(fx.plan._settings_store.snapshot()['poster'], selected)
        self.assertEqual(accepted['frontier']['role'], original['frontier']['role'])
        self.assertEqual(accepted['receipts'], original['receipts'])
        response, frames, _ = fx.call(32016, {'poster_girl': selected})
        self.assertNotIn(28007, [row.command for row in frames])
        self.assertEqual(self.assert_owners()['role_tasks'], accepted['role_tasks'])
        stable = fx.state_summary()
        fx.cold()
        self.assertEqual(fx.state_summary(), stable)
        reconstruction = self.namespace['verify_reconstruction'](fx.plan._settings_store.backend)
        self.assertGreaterEqual(reconstruction['commits'], 3)

    def test_ordinary_heart_text_is_not_an_archive_story_completion(self):
        fx = self.fx
        fx.open()
        before = fx.state_summary()
        response, frames, _ = fx.call(14102, {'archive_id': 1084, 'text_list': [1]})
        self.assertEqual(response['result'], 0)
        self.assertNotIn(28007, [row.command for row in frames])
        after = self.assert_owners()
        self.assertEqual(after['role_tasks'][160186]['progress'], 0)
        self.assertEqual(fx.plan._settings_store.snapshot()['archive_text_reads']['1084'], [1])
        self.assertEqual(after['frontier']['role'], before['frontier']['role'])
        fx.cold()
        self.assertEqual(fx.state_summary(), after)

    def test_native_user_action_body_frame_and_sql_failures_are_atomic(self):
        for command, fault in ((command, fault) for command in (32042, 32016)
                               for fault in ('body', 'frame', 'sql')):
            with self.subTest(command=command, fault=fault):
                path = Path(self.temp.name) / f'{command}-{fault}'
                path.mkdir()
                namespace = _modern_factory_namespace(path, _NOW)
                self.addCleanup(setattr, namespace['auth'], 'NOW', namespace['previous_auth_now'])
                fx = _ModernSqlFixture(namespace)
                self.addCleanup(fx.close)
                fx.open()
                before = fx.state_summary()
                if fault == 'body':
                    original = fx.plan._codec.encode
                    def encode(message, value):
                        if message == f'p32_pb.sc_{command + 1}':
                            raise CodecError('injected-user-action-body')
                        return original(message, value)
                    boundary = patch.object(fx.plan._codec, 'encode', side_effect=encode)
                elif fault == 'frame':
                    original = account.encode_server_frame
                    def frame_encode(value):
                        if value.command == command + 1:
                            raise FramingError('injected-user-action-frame')
                        return original(value)
                    boundary = patch.object(account, 'encode_server_frame', side_effect=frame_encode)
                else:
                    boundary = patch.object(fx.plan._settings_store.backend, 'commit',
                        side_effect=StoreError('injected-user-action-sql'))
                with boundary, self.assertRaises((InitializationError, CodecError, FramingError, StoreError)):
                    fx.call(command, {'role_id': 1084} if command == 32042 else {'poster_girl': 1039})
                self.assertEqual(fx.state_summary(), before)

    def test_five_actual_daily_claims_unlock_offer_once_without_backfilling_next_offer(self):
        fx = self.fx
        fx.open()
        original_seed = deepcopy(fx.plan._seed)
        for day in range(5):
            if day:
                fx.auth.NOW = _NOW + day * 86400
                fx.reconnect()
            response, _, _ = fx.call(28010, {'id': 6001})
            self.assertEqual(response['result'], 0)
            summary = self.assert_owners()
            self.assertEqual(summary['role_tasks'][110001]['progress'], day + 1)
            self.assertNotIn(110002, summary['role_tasks'])
            before = fx.state_summary()
            duplicate, _, _ = fx.call(28010, {'id': 6001})
            self.assertEqual(duplicate, {'result': 0})  # established idempotent task ACK
            self.assertEqual(fx.state_summary(), before)
        response, _, _ = fx.call(28010, {'id': 110001})
        self.assertEqual(response['result'], 0)
        claimed = self.assert_owners()
        self.assertEqual(claimed['role_tasks'][110001]['complete_flag'], 1)
        self.assertEqual(claimed['role_tasks'][110002]['progress'], 0)
        self.assertNotIn(110003, claimed['role_tasks'])
        receipt = [row for row in claimed['receipts']
                   if row[1] == 'task_reward_permanent' and '110001' in row[0]]
        self.assertEqual(len(receipt), 1)
        duplicate, _, _ = fx.call(28010, {'id': 110001})
        self.assertEqual(duplicate, {'result': 0})
        self.assertEqual(fx.state_summary(), claimed)
        fx.cold()
        self.assertEqual(fx.state_summary(), claimed)
        self.assertEqual(fx.plan._seed, original_seed)
