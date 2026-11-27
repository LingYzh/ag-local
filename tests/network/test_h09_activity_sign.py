"""Synthetic SQLite coverage of the shared 11081 sign facts."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame, FramingError


class ActivitySignSqlTests(TestCase):
    def test_daily_preflight_atomic_repeat_and_cold_recovery(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'activity_sign_fixture'}
        exec(compile(source, 'activity_sign_fixture', 'exec'), ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        previous = ns['auth'].NOW; self.addCleanup(setattr, ns['auth'], 'NOW', previous)
        ns['auth'].NOW = ns['NOW']
        path, _, inputs, config = ns['prepare'](True)
        plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
        try:
            game, _ = ns['auth'].authenticate(plan, session)
            init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
            body = plan._codec.encode('p11_pb.cs_11081', {'activity_id': 3})
            initial = plan._settings_store.backend.revision
            encode = plan._codec.encode
            def fail_body(name, value):
                if name == 'p11_pb.sc_11082': raise CodecError('injected')
                return encode(name, value)
            from v5_server.business import h07_account_snapshot as account
            original_frame = account.encode_server_frame
            def fail_frame(frame):
                if frame.command == 11082: raise FramingError('injected')
                return original_frame(frame)
            for failure in (patch.object(plan._codec, 'encode', side_effect=fail_body),
                            patch.object(account, 'encode_server_frame', side_effect=fail_frame),
                            patch.object(plan._settings_store.backend, 'commit', side_effect=StoreError('injected'))):
                with failure, self.assertRaises((InitializationError, CodecError, FramingError)):
                    game.handle(ClientFrame(11081, 1, 0, body, 8))
                self.assertEqual(plan._settings_store.backend.revision, initial)
                game.close(); game, _ = ns['auth'].authenticate(plan, session)
                init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
            reply = game.handle(ClientFrame(11081, 1, 0, body, 8)); game.responses_sent(reply)
            self.assertEqual([frame.command for frame in reply], [17023, 11082])
            result = plan._codec.decode('p11_pb.sc_11082', reply[-1].body)
            self.assertEqual((result['result'], result['sign_num']), (0, 1))
            seven_body = plan._codec.encode('p11_pb.cs_11081', {'activity_id': 4400101})
            seven = game.handle(ClientFrame(11081, 2, reply[-1].server_index, seven_body, 8))
            game.responses_sent(seven)
            self.assertEqual([frame.command for frame in seven], [17023, 11082])
            seven_result = plan._codec.decode('p11_pb.sc_11082', seven[-1].body)
            self.assertEqual((seven_result['result'], seven_result['sign_num']), (0, 1))
            revision = plan._settings_store.backend.revision
            game.close(); plan._settings_store.close()
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            game, _ = ns['auth'].authenticate(plan, session)
            init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
            retry = game.handle(ClientFrame(11081, 1, 0, body, 8))
            self.assertEqual([frame.command for frame in retry], [11082])
            self.assertEqual(plan._codec.decode('p11_pb.sc_11082', retry[0].body), result)
            self.assertEqual(plan._settings_store.backend.revision, revision)
            game.responses_sent(retry)
            seven_retry = game.handle(ClientFrame(11081, 2, retry[-1].server_index, seven_body, 8))
            self.assertEqual(plan._codec.decode('p11_pb.sc_11082', seven_retry[-1].body), seven_result)
            self.assertEqual(plan._settings_store.backend.revision, revision)
            from v5_server.business.h09_confirmed_effects import verify_reconstruction
            self.assertGreater(verify_reconstruction(plan._settings_store.backend)['commits'], 0)
        finally:
            plan._settings_store.close()
