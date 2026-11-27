"""Synthetic qualification and deterministic month-card settlement tests."""
from copy import deepcopy
import unittest

from v5_server.business import h08_month_card_tip as card

NOW = 1794300000


def values():
    return {10503: {'timestamp': NOW - 86400}, 34101: {
        'buy_timestamp': NOW - 86400, 'is_sign': 0, 'total_sign_times': 0,
        'total_sign_receive_list': [], 'daily_record': [], 'is_expire_tip': 0,
        'template_id': 2}, 15009: {'currency_list': []}, 17009: {'material_list': []}}


class BigCardTests(unittest.TestCase):
    def test_active_first_day_grants_deterministic_pool_and_milestone(self):
        source = values(); projector = card.Projector(source)
        tx = {'kind': 'big_month_card_daily', 'target_id': 1, 'items': [], 'timestamp': NOW,
              'request': {'day': card.logical_day(NOW), 'pool_index': 1}}
        balances, sources = {}, {}
        rewards = projector.apply(tx, {}, source, balances, sources)
        self.assertEqual(rewards, [{'id': 1, 'num': 100}, {'id': 38, 'num': 10}, {'id': 40103, 'num': 3}])
        self.assertEqual(projector._provider['total_sign_times'], 1)
        self.assertEqual(projector._provider['daily_record'], [{'index': 1, 'times': 1}])
        with self.assertRaisesRegex(ValueError, 'already-claimed'):
            projector.preview(tx, {}, source)

    def test_no_qualification_and_incomplete_old_day_fail_closed(self):
        source = values()
        source[34101]['buy_timestamp'] = 0
        with self.assertRaisesRegex(ValueError, 'inactive'):
            card.eligible_pool(source[34101], NOW, None)
        source = values(); source[34101]['buy_timestamp'] = NOW - 40 * 86400
        with self.assertRaisesRegex(ValueError, 'expired'):
            card.eligible_pool(source[34101], NOW, None)
        source = values(); source[34101]['is_sign'] = 1; source[10503]['timestamp'] = 0
        projector = card.Projector(deepcopy(source))
        with self.assertRaisesRegex(ValueError, 'already-claimed'):
            card.eligible_pool(projector._provider, NOW, projector._last_claim_day)

    def test_synthetic_sql_receipt_and_cold_same_day(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from v5_server.business import h07_account_snapshot as fresh
        from v5_server.network.framing import ClientFrame
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'big_card_fixture'}; exec(compile(source, 'big_card_fixture', 'exec'), ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        previous = ns['auth'].NOW; self.addCleanup(setattr, ns['auth'], 'NOW', previous)
        ns['auth'].NOW = ns['NOW']
        original = fresh._build_fresh_save
        def fixture(*args, **kwargs):
            built = original(*args, **kwargs)
            provider = next(row['values'] for row in built['seed']['records'] if row['command'] == 34101)
            provider['buy_timestamp'] = ns['NOW'] - 86400
            seed_hash = fresh.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = seed_hash
            if 'backhome_details' in built['navigation']:
                built['navigation']['backhome_details']['seed_sha256'] = seed_hash
            built['progression']['seed_sha256'] = seed_hash
            return built
        class FirstChoice:
            def choice(self, values): return values[0]
        with patch.object(fresh, '_build_fresh_save', side_effect=fixture):
            path, _, inputs, config = ns['prepare'](True)
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            try:
                game, _ = ns['auth'].authenticate(plan, session)
                init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                body = plan._codec.encode('p34_pb.cs_34110', {})
                from v5_server.network.codec import CodecError
                from v5_server.network.framing import FramingError
                from v5_server.business.h07_initialization import InitializationError
                from v5_server.business.h09_sqlite_store import StoreError
                original_encode = plan._codec.encode
                def fail_body(name, value):
                    if name == 'p34_pb.sc_34111': raise CodecError('injected')
                    return original_encode(name, value)
                original_frame = fresh.encode_server_frame
                def fail_frame(outbound):
                    if outbound.command == 34101: raise FramingError('injected')
                    return original_frame(outbound)
                initial_revision = plan._settings_store.backend.revision
                for failure in (patch.object(plan._codec, 'encode', side_effect=fail_body),
                                patch.object(fresh, 'encode_server_frame', side_effect=fail_frame),
                                patch.object(plan._settings_store.backend, 'commit',
                                             side_effect=StoreError('sqlite-save-injected'))):
                    with failure, patch('secrets.SystemRandom', return_value=FirstChoice()):
                        with self.assertRaises((InitializationError, CodecError, FramingError)):
                            game.handle(ClientFrame(34110, 1, 0, body, 8))
                    self.assertEqual(plan._settings_store.backend.revision, initial_revision)
                    game.close(); game, _ = ns['auth'].authenticate(plan, session)
                    init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                with patch('secrets.SystemRandom', return_value=FirstChoice()):
                    reply = game.handle(ClientFrame(34110, 1, 0, body, 8))
                game.responses_sent(reply)
                self.assertEqual([frame.command for frame in reply], [17023, 34111, 34101])
                self.assertEqual(plan._codec.decode('p34_pb.sc_34111', reply[1].body)['total_sign_times'], 1)
                revision = plan._settings_store.backend.revision
                game.close(); plan._settings_store.close()
                plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
                game, _ = ns['auth'].authenticate(plan, session)
                init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                with patch('secrets.SystemRandom', side_effect=AssertionError('same-day retry sampled')):
                    refused = game.handle(ClientFrame(34110, 1, 0, body, 8))
                self.assertEqual(plan._codec.decode('p34_pb.sc_34111', refused[-1].body)['result'], 2)
                self.assertEqual(plan._settings_store.backend.revision, revision)
                game.responses_sent(refused)
                plan._clock = lambda: ns['NOW'] + 86400
                provider = next(value for item, value in zip(plan._items, plan._provider_values(plan._now()))
                                if item[0] == 34101)
                self.assertEqual(provider['is_sign'], 0)
                with patch('secrets.SystemRandom', return_value=FirstChoice()):
                    second = game.handle(ClientFrame(34110, 2, refused[-1].server_index, body, 8))
                self.assertEqual(plan._codec.decode('p34_pb.sc_34111', second[-2].body)['total_sign_times'], 2)
                from v5_server.business.h09_confirmed_effects import verify_reconstruction
                with patch('secrets.SystemRandom', side_effect=AssertionError('reconstruction sampled')):
                    self.assertGreater(verify_reconstruction(plan._settings_store.backend)['commits'], 0)
            finally:
                plan._settings_store.close()
