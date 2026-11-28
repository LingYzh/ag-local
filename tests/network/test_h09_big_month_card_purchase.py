"""Native 34114 big-month-card purchase and cold daily-claim coverage."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from v5_server.business import h08_month_card_tip as card
from v5_server.business import h08_item_grant_rules
from v5_server.business.h08_item_grants import wallet_provider
from v5_server.business.h07_role_transactions import RULES_SHA256 as ROLE_RULES_SHA256


ROOT = Path(__file__).resolve().parents[2]
NOW = 1_794_300_000


class FirstChoice:
    @staticmethod
    def choice(values):
        return values[0]


class BigMonthCardPurchaseTests(unittest.TestCase):
    def _fixture_namespace(self, temp_root):
        source = (ROOT / 'qa' / 'resume-20261110' / 'policy10_sql_qa.py').read_text(
            encoding='utf-8',
        ).split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass',
        ).replace('auth.NOW = NOW', 'pass')
        namespace = {'__name__': 'big_month_card_purchase_fixture'}
        exec(compile(source, 'big_month_card_purchase_fixture', 'exec'), namespace)
        namespace['OUT'] = Path(temp_root)
        previous = namespace['auth'].NOW
        self.addCleanup(setattr, namespace['auth'], 'NOW', previous)
        namespace['auth'].NOW = namespace['NOW']
        return namespace

    def _with_purchase_seed(self, built):
        provider = next(row['values'] for row in built['seed']['records']
                        if row['command'] == 34101)
        provider['buy_timestamp'] = 0
        currencies = next(row['values'] for row in built['seed']['records']
                          if row['command'] == 15009)['currency_list']
        currencies.extend([
            {'id': 30, 'num': 800},
            {'id': 31, 'num': 1000},
            {'id': 32, 'num': 500},
        ])
        # Keep the independently bound navigation and progression artifacts
        # paired with the synthetic seed change.
        from v5_server.business import h07_account_snapshot as fresh
        seed_hash = fresh.fresh_digest(built['seed'])
        built['navigation']['seed_sha256'] = seed_hash
        if 'backhome_details' in built['navigation']:
            built['navigation']['backhome_details']['seed_sha256'] = seed_hash
        built['progression']['seed_sha256'] = seed_hash
        return built

    def test_purchase_uses_pc_wallet_order_and_durable_projection(self):
        with TemporaryDirectory() as temporary:
            fixture = self._fixture_namespace(temporary)
            fresh = fixture['fresh']
            original = fresh._build_fresh_save
            def seeded_build(*args, **kwargs):
                return self._with_purchase_seed(original(*args, **kwargs))

            patched_builder = patch.object(fresh, '_build_fresh_save', side_effect=seeded_build)
            patched_builder.start()
            self.addCleanup(patched_builder.stop)
            path, _ident, inputs, config = fixture['prepare'](True)
            plan, session = fixture['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            game, _ = fixture['auth'].authenticate(plan, session)
            try:
                init = game.handle(fixture['ClientFrame'](10200, 0, 0, b'', 8))
                game.responses_sent(init)
                purchase_body = plan._codec.encode('p34_pb.cs_34114', {})
                reply = game.handle(fixture['ClientFrame'](34114, 1, 0, purchase_body, 8))
                game.responses_sent(reply)

                result = plan._codec.decode(
                    'p34_pb.sc_34115', next(frame.body for frame in reply if frame.command == 34115),
                )
                provider = plan._codec.decode(
                    'p34_pb.sc_34101', next(frame.body for frame in reply if frame.command == 34101),
                )
                currency_note = plan._codec.decode(
                    'p17_pb.sc_17023', next(frame.body for frame in reply if frame.command == 17023),
                )
                self.assertEqual(result, {'result': 0})
                self.assertEqual(provider['buy_timestamp'], fixture['NOW'])
                self.assertEqual(provider['total_sign_times'], 0)
                self.assertEqual(provider['is_sign'], 0)
                self.assertEqual({row['id']: row['num'] for row in currency_note['normal_items']},
                                 {31: 600, 32: 0})
                self.assertEqual(wallet_provider(30), 15009)
                self.assertEqual(h08_item_grant_rules.ITEM_RULES[30]['type'], 1)

                revision = plan._settings_store.backend.revision
                duplicate = game.handle(fixture['ClientFrame'](
                    34114, 2, reply[-1].server_index, purchase_body, 8,
                ))
                game.responses_sent(duplicate)
                self.assertEqual(plan._codec.decode('p34_pb.sc_34115', duplicate[-1].body),
                                 {'result': 2})
                self.assertEqual(plan._settings_store.backend.revision, revision)

                game.close()
                plan._settings_store.close()
                plan, session = fixture['auth'].make_plan(inputs, config, path / 'save.sqlite3')
                game, _ = fixture['auth'].authenticate(plan, session)
                init = game.handle(fixture['ClientFrame'](10200, 0, 0, b'', 8))
                game.responses_sent(init)
                provider = next(value for command, value in zip(
                    plan._items, plan._provider_values(plan._now()), strict=True,
                ) if command[0] == 34101)
                self.assertEqual(provider['buy_timestamp'], fixture['NOW'])
                claim_body = plan._codec.encode('p34_pb.cs_34110', {})
                with patch('secrets.SystemRandom', return_value=FirstChoice()):
                    claim = game.handle(fixture['ClientFrame'](34110, 1, 0, claim_body, 8))
                self.assertEqual(plan._codec.decode(
                    'p34_pb.sc_34111', next(frame.body for frame in claim if frame.command == 34111),
                )['result'], 0)
            finally:
                game.close()
                plan._settings_store.close()

    def test_purchase_projector_rejects_same_cycle_and_resets_progress_on_later_cycle(self):
        values = {
            34101: {
                'buy_timestamp': 0, 'is_expire_tip': 1, 'is_sign': 1,
                'template_id': 2, 'total_sign_times': 7,
                'total_sign_receive_list': [201], 'daily_record': [{'index': 1, 'times': 3}],
                'extension': {'preserve': True},
            },
            15009: {'currency_list': [
                {'id': 30, 'num': 800}, {'id': 31, 'num': 1000}, {'id': 32, 'num': 500},
            ]},
        }
        balances = {30: 800, 31: 1000, 32: 500}
        sources = {item_id: 15009 for item_id in balances}
        tx = card.make_transaction_from_seed(34114, {}, NOW, values)
        self.assertIsNotNone(tx)
        projector = card.Projector(values)
        projector.apply(tx, {}, values, balances, sources)
        projected = projector.render_into({})[34101]
        self.assertEqual(balances, {30: 800, 31: 600, 32: 0})
        self.assertEqual(projected['total_sign_times'], 0)
        self.assertEqual(projected['is_sign'], 0)
        self.assertEqual(projected['is_expire_tip'], 0)
        self.assertEqual(projected['extension'], {'preserve': True})
        self.assertIsNone(projector._last_claim_day)
        balances[31] += 300
        for row in values[15009]['currency_list']:
            row['num'] = balances[row['id']]

        duplicate = {
            'kind': 'big_month_card_purchase', 'target_id': 1, 'items': [],
            'timestamp': NOW + 86400, 'request': {},
        }
        with self.assertRaisesRegex(ValueError, 'already-purchased'):
            projector.preview(duplicate, {}, values)

        next_cycle = {
            'kind': 'big_month_card_purchase', 'target_id': 1, 'items': [],
            'timestamp': NOW + 32 * 86400, 'request': {},
        }
        projector.apply(next_cycle, {}, values, balances, sources)
        self.assertEqual(projector._provider['buy_timestamp'], next_cycle['timestamp'])
        self.assertEqual(projector._provider['total_sign_times'], 0)

    def test_native_protocol_admission_and_rules_hashes(self):
        from v5_server.business import h07_local_initialization as initialization
        from tools.lab import local_service_binding as admission
        from v5_server.business.h06_session import SCHEMA_SHA256
        from v5_server.network.codec import Codec
        codec = Codec((ROOT / 'v5_server' / 'artifacts' / 'app307-resource321-static'
                       / 'schema.json').read_bytes(), SCHEMA_SHA256)
        request = codec.decode('p34_pb.cs_34114', codec.encode('p34_pb.cs_34114', {}))
        response = {'result': 0}
        self.assertEqual(request, {})
        self.assertEqual(codec.decode('p34_pb.sc_34115',
                                      codec.encode('p34_pb.sc_34115', response)), response)
        self.assertIn(34114, initialization.STAGE_CONTRACT.authentication_handlers)
        self.assertIn(34114, admission.CORE_BUSINESS_AUTHENTICATION_HANDLERS)
        self.assertEqual(len(ROLE_RULES_SHA256), 64)
        self.assertEqual(len(card.RULES_SHA256), 64)
        self.assertEqual(card.TRANSACTION_KINDS & {'big_month_card_purchase'},
                         {'big_month_card_purchase'})


if __name__ == '__main__':
    unittest.main()
