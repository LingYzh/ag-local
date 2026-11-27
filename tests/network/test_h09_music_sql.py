"""Synthetic fresh SQLite music record and permanent claim integration."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from v5_server.network.framing import ClientFrame, FramingError
from v5_server.network.codec import CodecError
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError


class MusicSqlTests(TestCase):
    def test_record_claim_and_cold_recovery(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'music_fixture'}; exec(compile(source, 'music_fixture', 'exec'), ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        previous = ns['auth'].NOW; self.addCleanup(setattr, ns['auth'], 'NOW', previous)
        ns['auth'].NOW = ns['NOW']
        path, _, inputs, config = ns['prepare'](True)
        with ns['auth'].forbid_scan()[0], ns['auth'].forbid_scan()[1]:
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
        def handle(frame):
            with ns['auth'].forbid_scan()[0], ns['auth'].forbid_scan()[1]:
                return game.handle(frame)
        try:
            game, _ = ns['auth'].authenticate(plan, session)
            init = handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
            record = plan._codec.encode('p61_pb.cs_61048', {'id': 1, 'score': 39200, 'state': 1, 'other_data': []})
            reply = handle(ClientFrame(61048, 1, 0, record, 8)); game.responses_sent(reply)
            self.assertEqual(plan._codec.decode('p61_pb.sc_61049', reply[-1].body)['result'], 0)
            claim = plan._codec.encode('p61_pb.cs_61050', {'id_list': [1]})
            invalid = plan._codec.encode('p61_pb.cs_61050', {'id_list': [1, 2]})
            before = plan._settings_store.backend.revision
            rejected = handle(ClientFrame(61050, 2, reply[-1].server_index, invalid, 8)); game.responses_sent(rejected)
            self.assertEqual(plan._codec.decode('p61_pb.sc_61051', rejected[-1].body)['result'], 2)
            self.assertEqual(plan._settings_store.backend.revision, before)
            from v5_server.business import h07_account_snapshot as account
            original_encode, original_frame = plan._codec.encode, account.encode_server_frame
            def fail_body(name, value):
                if name == 'p61_pb.sc_61051': raise CodecError('injected')
                return original_encode(name, value)
            def fail_frame(frame):
                if frame.command == 61051: raise FramingError('injected')
                return original_frame(frame)
            for failure in (patch.object(plan._codec, 'encode', side_effect=fail_body),
                            patch.object(account, 'encode_server_frame', side_effect=fail_frame),
                            patch.object(plan._settings_store.backend, 'commit', side_effect=StoreError('injected'))):
                with failure, self.assertRaises((InitializationError, CodecError, FramingError)):
                    handle(ClientFrame(61050, 3, rejected[-1].server_index, claim, 8))
                self.assertEqual(plan._settings_store.backend.revision, before)
                game.close(); game, _ = ns['auth'].authenticate(plan, session)
                init = handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                rejected = init
            reply = handle(ClientFrame(61050, 3, rejected[-1].server_index, claim, 8)); game.responses_sent(reply)
            self.assertIn(14019,{frame.command for frame in reply})
            self.assertNotIn(14009,{frame.command for frame in reply})
            result = plan._codec.decode('p61_pb.sc_61051', reply[-1].body)
            self.assertEqual(result['result'], 0)
            self.assertTrue(result['reward_list'])
            revision = plan._settings_store.backend.revision
            game.close(); plan._settings_store.close()
            with ns['auth'].forbid_scan()[0], ns['auth'].forbid_scan()[1]:
                plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            game, _ = ns['auth'].authenticate(plan, session)
            init = handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
            retry = handle(ClientFrame(61050, 1, 0, claim, 8))
            self.assertEqual(plan._codec.decode('p61_pb.sc_61051', retry[-1].body)['result'], 2)
            self.assertEqual(plan._settings_store.backend.revision, revision)
            from v5_server.business.h09_confirmed_effects import verify_reconstruction
            self.assertGreater(verify_reconstruction(plan._settings_store.backend)['commits'], 0)
        finally:
            plan._settings_store.close()
