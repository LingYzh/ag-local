"""Actual-authentication newbie activation on disposable SQLite saves."""
from copy import deepcopy
import importlib
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h07_initialization as initialization
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.network.codec import CodecError
from v5_server.network.framing import FramingError


class NewbieActivationSqlTests(TestCase):
    def setUp(self):
        fixture_type = importlib.import_module(
            'tests.network.test_h09_rogueteam_outside_sql').RogueTeamOutsideSqlTests
        self.real_open = fixture_type.open
        # Prepare a real pristine policy10 SQL account, then let these tests
        # choose when to send its first actual10200. No state is seeded.
        with patch.object(fixture_type, 'open', lambda _fixture: None):
            self.fx = _borrow_policy10_fixture(self)

    def _open(self):
        self.real_open(self.fx)

    def _provider(self):
        rows = [frame for frame in self.fx.init_frames if frame.command == 59001]
        self.assertEqual(len(rows), 1)
        self.assertNotIn(59011, [frame.command for frame in self.fx.init_frames])
        return self.fx.plan._codec.decode('p59_pb.sc_59001', rows[0].body)

    def _snapshot(self):
        runtime = self.fx.plan._sqlite_runtime
        return {'summary': self.fx.auth.summary(self.fx.plan),
                'login': deepcopy(runtime.actual_login_state),
                'role_anchor': getattr(runtime.role_state.get('task_projector'), 'anchor', None),
                'task_anchor': runtime.task_state['projector'].anchor,
                'activation': deepcopy(getattr(runtime.role_state['gear_projectors'].get(59001), '_provider', None))}

    def test_actual_login_anchor_survives_sign_duplicate_cold_day_gap_and_clock_rollback(self):
        original_seed = deepcopy(self.fx.plan._seed)
        before = self._snapshot()
        self.assertIsNone(before['role_anchor'])
        self.assertIsNone(before['task_anchor'])
        self.assertIsNone(before['activation'])
        self._open()
        provider = self._provider()
        anchor = self.fx.auth.NOW
        self.assertEqual(provider['trigger_time'], anchor)
        self.assertEqual(self._snapshot()['role_anchor'], anchor)
        self.assertEqual(self._snapshot()['task_anchor'], anchor)
        self.assertEqual(provider['newbie_sign']['now_sign_times'], 0)
        first, _frames, _ = self.fx.call(59002, {})
        self.assertEqual(first['result'], 0)
        # First acquisition also makes its real home-recovery baseline
        # eligible. Let normal authenticated maintenance record that baseline
        # before asserting that another reward request is wholly read-only.
        self.fx.reconnect()
        self.assertEqual(self._provider()['trigger_time'], anchor)
        self.assertEqual(self._provider()['newbie_sign']['now_sign_times'], 1)
        after_sign = self._snapshot()
        duplicate, _frames, _ = self.fx.call(59002, {})
        self.assertEqual(duplicate['result'], 2)
        self.assertEqual(self._snapshot(), after_sign)
        self.fx.cold()
        restored = self._provider()
        self.assertEqual(restored['trigger_time'], anchor)
        self.assertEqual(restored['newbie_sign']['now_sign_times'], 1)
        self.assertEqual(self._snapshot(), after_sign)
        self.fx.auth.NOW += 4 * 86400
        self.fx.reconnect()
        self.assertEqual(self._provider()['trigger_time'], anchor)
        self.assertEqual(self._provider()['newbie_sign']['now_sign_times'], 1)
        self.assertEqual(self._snapshot()['role_anchor'], anchor)
        self.assertEqual(self._snapshot()['task_anchor'], anchor)
        current = self._snapshot()
        forward_time = self.fx.auth.NOW
        self.fx.auth.NOW = anchor - 1
        self.fx.reconnect()
        self.assertEqual(self._provider()['trigger_time'], anchor)
        self.assertEqual(self._snapshot(), current)
        self.fx.auth.NOW = forward_time
        self.fx.reconnect()
        self.assertEqual(self._provider()['trigger_time'], anchor)
        self.assertEqual(self.fx.plan._seed, original_seed)

    def test_first_authentication_body_frame_and_sql_failures_do_not_activate(self):
        baseline = self._snapshot()
        codec = self.fx.plan._codec
        encode = codec.encode

        def fail_body(name, values):
            if name == 'p59_pb.sc_59001':
                raise CodecError('injected-newbie-activation-body')
            return encode(name, values)

        cases = (
            patch.object(codec, 'encode', side_effect=fail_body),
            patch.object(initialization, 'encode_server_frame', side_effect=FramingError('injected-newbie-activation-frame')),
            patch.object(self.fx.plan._settings_store.backend, 'commit', side_effect=StoreError('injected-newbie-activation-sql')),
        )
        for fault in cases:
            with self.subTest(fault=fault.attribute):
                with fault, self.assertRaises((InitializationError, CodecError, FramingError, StoreError)):
                    self._open()
                self.assertEqual(self._snapshot(), baseline)
                self.fx.game.close()
        self._open()
        self.assertEqual(self._provider()['trigger_time'], self.fx.auth.NOW)
        self.fx.cold()
        self.assertEqual(self._provider()['trigger_time'], self.fx.auth.NOW)
