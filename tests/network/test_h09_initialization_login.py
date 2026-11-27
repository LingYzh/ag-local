"""Authenticated initialization must prepare its complete wire batch before login commit."""
from contextlib import contextmanager
import unittest
from unittest.mock import patch

from tests.network import test_h07_initialization as fixture
from v5_server.business import h07_initialization as initialization
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h06_session import SessionError
from v5_server.network.framing import ClientFrame, MAX_SERVER_FRAME_BYTES, encode_server_frame


class InitializationLoginBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.H07InitializationTests.setUpClass()

    def setUp(self):
        self.h = fixture.H07InitializationTests('runTest')
        self.h.setUp()
        self.events = []
        self.token = {'request_token': {'preflight': False}}
        @contextmanager
        def transaction(now):
            self.events.append(('begin', now))
            try:
                yield self.token
            finally:
                self.events.append(('end', now))
        self.h.plan._actual_login_transaction = transaction
        self.h.plan._commit_actual_login = lambda token: self.events.append(('commit', token))

    def authenticated(self):
        return self.h.authenticate()[0]

    def assert_uncommitted(self):
        self.assertFalse(any(event[0] == 'commit' for event in self.events))
        self.assertEqual([event[0] for event in self.events], ['begin', 'end'])

    def test_preview_gateway_and_authentication_do_not_observe_a_login(self):
        self.h.plan._encode_provider_bodies(self.h.now[0])
        self.authenticated()
        self.assertEqual(self.events, [])

    def test_all_frames_fit_and_connection_is_uninitialized_at_commit(self):
        game = self.authenticated()
        with patch.object(initialization, 'encode_server_frame', wraps=encode_server_frame) as encode:
            def commit(token):
                self.assertIs(token, self.token)
                self.assertNotEqual(game.state, 'initialized')
                self.assertEqual(encode.call_count, len(self.h.plan._items))
                self.events.append(('commit', token))
            self.h.plan._commit_actual_login = commit
            frames = game.handle(self.h.boundary_frame())
        self.assertEqual(game.state, 'initialized')
        self.assertEqual(len(frames), len(self.h.plan._items))
        self.assertEqual([event[0] for event in self.events], ['begin', 'commit', 'end'])

    def test_invalid_authenticated_boundary_never_opens_observation(self):
        game = self.authenticated()
        with self.assertRaises((InitializationError, SessionError)):
            game.handle(ClientFrame(10200, 0, 0, b'', 9))
        self.assertEqual(self.events, [])

    def test_provider_encoding_failure_discards_observation(self):
        game = self.authenticated()
        with patch.object(self.h.plan, '_encode_provider_bodies', side_effect=InitializationError('fixture-encoding-failed')):
            with self.assertRaises(InitializationError):
                game.handle(self.h.boundary_frame())
        self.assert_uncommitted()
        self.assertEqual(game.state, 'failed')

    def test_wire_frame_limit_failure_discards_successfully_prepared_bodies(self):
        game = self.authenticated()
        bodies = self.h.plan._encode_provider_bodies(self.h.now[0])
        oversized = (b'x' * MAX_SERVER_FRAME_BYTES, *bodies[1:])
        with patch.object(self.h.plan, '_encode_provider_bodies', return_value=oversized):
            with self.assertRaisesRegex(InitializationError, 'initialization-frame-encoding-failed'):
                game.handle(self.h.boundary_frame())
        self.assert_uncommitted()
        self.assertEqual(game.state, 'failed')

    def test_extra_login_provider_is_required_before_commit_and_index_limit(self):
        game = self.authenticated()
        self.h.plan._actual_login_initialization_notification = lambda: (
            17027, 'p17_pb.sc_17027', {'version':2, 'open_sign':False, 'login_days':1})
        game._next_server_index = initialization.MAX_SERVER_INDEX
        with self.assertRaisesRegex(InitializationError, 'server-index-exhausted'):
            game.handle(self.h.boundary_frame())
        self.assert_uncommitted()

    def test_missing_seed_login_provider_precedes_final_clock(self):
        game = self.authenticated()
        self.h.plan._actual_login_initialization_notification = lambda: (
            17027, 'p17_pb.sc_17027', {'version':2, 'open_sign':False, 'login_days':1})
        frames = game.handle(self.h.boundary_frame())
        self.assertEqual([frame.command for frame in frames][-2:], [17027, 10201])
        self.assertEqual([event[0] for event in self.events], ['begin', 'commit', 'end'])

    def test_failed_commit_does_not_expose_initialized_state(self):
        game = self.authenticated()
        def fail(token):
            raise InitializationError('fixture-commit-failed')
        self.h.plan._commit_actual_login = fail
        with self.assertRaisesRegex(InitializationError, 'fixture-commit-failed'):
            game.handle(self.h.boundary_frame())
        self.assert_uncommitted()
        self.assertEqual(game.state, 'failed')
