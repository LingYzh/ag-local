from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from v5_server.business import h07_passport as passport


class PassportPeriodTests(unittest.TestCase):
    def test_adoption_preserves_observed_state_and_rollover_clears_it(self):
        now = 1_792_203_896
        values = {
            15009: {"currency_list": [{"id": 14, "num": 4100}]},
            17009: {"material_list": []},
            34031: {"battlepass_list_id": 20033, "is_start": 1,
                    "start_timestamp": now - 100, "end_timestamp": now + 900000,
                    "next_refresh_timestamp": now + 900000, "pay_level": 201,
                    "weekly_gain_exp": 3000,
                    "receive_info": [{"id": 33001, "is_pay": 0}]},
        }
        projector = passport.PassportProjector(values)
        balances, sources = {14: 4100}, {14: 15009}
        adoption = passport.weekly_period_intent(projector, now)
        self.assertEqual(adoption["request"]["premium_until"], now + 900000)
        projector.apply(adoption, balances, sources)
        self.assertEqual((balances[14], projector.weekly_gain_exp), (4100, 3000))
        self.assertEqual(projector.receive_info, [{"id": 33001, "is_pay": 0}])
        self.assertIsNone(passport.weekly_period_intent(projector, now))
        later = passport.weekly_period_start(now) + 604800
        rollover = passport.weekly_period_intent(projector, later)
        before = deepcopy(projector.__dict__)
        forged = deepcopy(rollover)
        forged["request"]["period_start"] += 604800
        with self.assertRaises(ValueError):
            projector.apply(forged, balances, sources)
        self.assertEqual(projector.__dict__, before)
        projector.apply(rollover, balances, sources)
        self.assertEqual((balances[14], projector.weekly_gain_exp, projector.receive_info), (0, 0, []))
        self.assertEqual(projector.status["pay_level"], 0)
        with self.assertRaises(ValueError):
            passport.weekly_period_intent(projector, now)

    def test_default_free_track_and_deep_pass_purchase(self):
        now = 1_792_203_896
        values = {15009: {"currency_list": []}, 17009: {"material_list": []},
                  34031: {"battlepass_list_id": 20033, "is_start": 1, "pay_level": 0,
                          "start_timestamp": now - 1, "end_timestamp": now + 100,
                          "next_refresh_timestamp": now + 101, "weekly_gain_exp": 0}}
        projector = passport.PassportProjector(values)
        balances, sources = {}, {}
        for transaction in passport.period_maintenance_intents(projector, now):
            self.assertEqual(projector.apply(transaction, balances, sources), [])
        self.assertEqual(projector.status["pay_level"], 201)
        self.assertEqual((balances, sources), ({}, {}))
        self.assertEqual(passport.period_maintenance_intents(projector, now), [])

        def buy(tier):
            return projector.apply({"kind": "passport_local_entitlement", "target_id": tier,
                                    "items": [], "timestamp": now}, balances, sources)

        with self.assertRaisesRegex(ValueError, "order-pass-already-entitled"):
            buy(1)
        self.assertEqual(buy(3), [{"id": 14, "num": 10000}])
        self.assertEqual((balances[14], projector.xp_balance, projector.status["pay_level"]),
                         (10000, 10000, 202))
        with self.assertRaises(ValueError):
            buy(2)
        reward = {"kind": "passport_reward_v2", "target_id": 33001,
                  "items": [{"id": 1, "num": 1}], "timestamp": now}
        self.assertTrue(projector.apply(reward, balances, sources))
        with self.assertRaises(ValueError):
            projector.apply(reward, balances, sources)
        later = passport.weekly_period_start(now) + 604800
        for transaction in passport.period_maintenance_intents(projector, later):
            self.assertEqual(projector.apply(transaction, balances, sources), [])
        self.assertEqual((projector.status["pay_level"], balances[14]), (201, 0))

    def test_current_period_upgrade_preserves_claims_xp_and_legacy_202_expiry(self):
        now = 1_792_203_896
        receive_info = [{"id": target, "is_pay": is_pay}
                        for target in range(33001, 33012) for is_pay in (0, 1)]
        values = {15009: {"currency_list": [{"id": 14, "num": 11500}]},
                  17009: {"material_list": []},
                  34031: {"battlepass_list_id": 20033, "is_start": 1, "pay_level": 202,
                          "start_timestamp": now - 100, "end_timestamp": now + 100,
                          "next_refresh_timestamp": now + 101, "weekly_gain_exp": 5000,
                          "receive_info": receive_info}}
        projector = passport.PassportProjector(values)
        balances, sources = {14: 11500}, {14: 15009}
        before_claims = deepcopy(projector.receive_info)
        intents = passport.period_maintenance_intents(projector, now)
        self.assertEqual([row["kind"] for row in intents], [
            "passport_period_adopt", "passport_period_free_track",
        ])
        for transaction in intents:
            self.assertEqual(projector.apply(transaction, balances, sources), [])
        self.assertEqual((projector.status["pay_level"], projector.xp_balance,
                          balances, projector.receive_info), (202, 11500, {14: 11500}, before_claims))
        self.assertEqual(passport.period_maintenance_intents(projector, now), [])

        projector._require_current(now + 101)
        self.assertEqual(projector.status["pay_level"], 201)
        self.assertEqual((projector.xp_balance, balances, projector.receive_info),
                         (11500, {14: 11500}, before_claims))
        already_claimed = {"kind": "passport_reward_v2", "target_id": 33011,
                           "items": [{"id": 1, "num": 1}], "timestamp": now + 101}
        with self.assertRaisesRegex(ValueError, "already-claimed"):
            projector.apply(already_claimed, balances, sources)

    def test_legacy_standard_order_keeps_old_replay_semantics_before_upgrade_fact(self):
        now = 1_792_203_896
        values = {15009: {"currency_list": []}, 17009: {"material_list": []},
                  34031: {"battlepass_list_id": 20033, "is_start": 1, "pay_level": 0,
                          "start_timestamp": now - 1, "end_timestamp": now + 100,
                          "next_refresh_timestamp": now + 101, "weekly_gain_exp": 0}}
        projector = passport.PassportProjector(values)
        balances, sources = {}, {}
        adoption = passport.weekly_period_intent(projector, now)
        projector.apply(adoption, balances, sources)
        standard_order = {"kind": "passport_local_entitlement", "target_id": 1,
                          "items": [], "timestamp": now}
        self.assertEqual(projector.apply(standard_order, balances, sources), [])
        self.assertEqual(projector.status["pay_level"], 201)
        self.assertEqual([row["kind"] for row in passport.period_maintenance_intents(projector, now)],
                         ["passport_period_free_track"])

    def test_gm_order_catalog_hides_default_tier_and_keeps_upgrade_products(self):
        from types import SimpleNamespace
        from v5_server.business import h08_recharge_rewards, h08_recharge_rewards_rules as products
        from v5_server.business import h09_local_orders

        now = 1_792_203_896
        values = {15009: {"currency_list": []}, 17009: {"material_list": []},
                  34031: {"battlepass_list_id": 20033, "is_start": 1, "pay_level": 0,
                          "start_timestamp": now - 1, "end_timestamp": now + 100,
                          "next_refresh_timestamp": now + 101, "weekly_gain_exp": 0}}
        projector = passport.PassportProjector(values)
        for transaction in passport.period_maintenance_intents(projector, now):
            projector.apply(transaction, {}, {})
        runtime = SimpleNamespace(role_state={"passport_projector": projector,
                                              "gear_projectors": {}, "balances": {}})
        class Backend:
            @staticmethod
            def index_map(_namespace):
                return {}
        store = SimpleNamespace(runtime=runtime, backend=Backend(), snapshot=lambda: {"revision": 1})
        plan = SimpleNamespace(_settings_store=store, _sqlite_runtime=runtime,
                               _role_transactions_enabled=True, _now=lambda: now,
                               _seed={"records": []})

        catalog = h09_local_orders.catalog(plan)
        product_ids = {row["productId"] for row in catalog["products"]}
        self.assertNotIn(201, product_ids)
        self.assertNotIn(211, product_ids)
        self.assertIn(202, product_ids)
        self.assertIn(203, product_ids)

        with self.assertRaisesRegex(ValueError, "order-pass-already-entitled"):
            h08_recharge_rewards.build_fulfillment(
                plan, products.resolve_product(201), "order", now, {},
            )
        fulfilled = h08_recharge_rewards.build_fulfillment(
            plan, products.resolve_product(202), "order", now, {},
        )
        self.assertEqual([row["target_id"] for row in fulfilled["transactions"]], [2])

    def test_monday_boundary_and_expired_premium(self):
        self.assertEqual(passport.weekly_period_start(334800), 334800)
        self.assertEqual(passport.weekly_period_start(334799), -270000)
        now = 1_792_203_896
        values = {15009: {"currency_list": []}, 17009: {"material_list": []},
                  34031: {"battlepass_list_id": 20033, "is_start": 1,
                          "start_timestamp": now - 1000, "end_timestamp": now - 1,
                          "next_refresh_timestamp": now - 1, "pay_level": 201,
                          "weekly_gain_exp": 0}}
        projector = passport.PassportProjector(values)
        self.assertEqual(passport.weekly_period_intent(projector, now)["request"]["premium_until"], 0)

        values[34031].update(end_timestamp=now + 100, next_refresh_timestamp=now + 100,
                             start_timestamp=now - 1000)
        projector = passport.PassportProjector(values)
        projector.apply(passport.weekly_period_intent(projector, now), {14: 0}, {14: 15009})
        projector._require_current(now + 101)
        self.assertEqual(projector.status['pay_level'], 0)

    def test_sql_claim_rollover_and_cold_reconstruction(self):
        from v5_server.business import h07_account_snapshot as account
        from v5_server.business.h09_confirmed_effects import verify_reconstruction
        from v5_server.network.framing import ClientFrame, FramingError
        from v5_server.network.codec import CodecError
        from v5_server.business.h07_initialization import InitializationError
        from v5_server.business.h09_sqlite_store import StoreError
        from v5_server.business.h07_settings_store import SettingsStoreError
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'passport_fixture'}
        exec(compile(source, 'passport_fixture', 'exec'), ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        old = ns['auth'].NOW; self.addCleanup(setattr, ns['auth'], 'NOW', old); ns['auth'].NOW = ns['NOW']
        original = account._build_fresh_save
        def fixture(*args, **kwargs):
            built = original(*args, **kwargs)
            values = {row['command']: row['values'] for row in built['seed']['records']}
            currencies = values[15009]['currency_list']
            currencies[:] = [row for row in currencies if row['id'] not in (1, 14)] + [
                {'id': 1, 'num': 1000}, {'id': 14, 'num': 1000}]
            # Synthetic inherited status: free level 1 was already claimed,
            # and the explicitly evidenced premium expires shortly.
            values[34031].update(pay_level=201, start_timestamp=ns['NOW'] - 100,
                                 end_timestamp=ns['NOW'] + 100,
                                 receive_info=[{'id': 33001, 'is_pay': 0}])
            seed = account.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = seed
            built['navigation']['backhome_details']['seed_sha256'] = seed
            built['progression']['seed_sha256'] = seed
            return built
        fresh_patch = patch.object(account, '_build_fresh_save', side_effect=fixture)
        fresh_patch.start(); self.addCleanup(fresh_patch.stop)
        path, _, inputs, config = ns['prepare'](True)
        plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
        clock = [ns['NOW']]; plan._clock = lambda: clock[0]
        try:
            game, _ = ns['auth'].authenticate(plan, session)
            init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
            def rpc(command, index, ack, body):
                payload = plan._codec.encode(f'p34_pb.cs_{command}', body)
                frames = game.handle(ClientFrame(command, index, ack, payload, 8))
                game.responses_sent(frames)
                return frames
            original_encode, original_frame = plan._codec.encode, account.encode_server_frame
            def fail_claim_body(name, value):
                if name == 'p34_pb.sc_34033':
                    raise CodecError('injected')
                return original_encode(name, value)
            def fail_claim_frame(frame):
                if frame.command == 34033:
                    raise FramingError('injected')
                return original_frame(frame)
            observe = plan._sqlite_runtime.observe_transition
            def corrupt_proof(position, transaction, before, after, values):
                observe(position, transaction, before, after, values)
                if transaction.get('kind') == 'passport_reward_v2':
                    relative = position - plan._sqlite_runtime.store.heads['role'].count
                    proof = plan._sqlite_runtime.event_proofs[('role', relative)]
                    proof['before_projector']._weekly_state['period_start'] -= 604800
            ack = init[-1].server_index
            for failure in (patch.object(plan._codec, 'encode', side_effect=fail_claim_body),
                            patch.object(account, 'encode_server_frame', side_effect=fail_claim_frame),
                            patch.object(plan._settings_store.backend, 'commit', side_effect=StoreError('injected')),
                            patch.object(plan._sqlite_runtime, 'observe_transition', side_effect=corrupt_proof)):
                revision, sequence = plan._settings_store.backend.revision, game._next_server_index
                with failure, self.assertRaises((InitializationError, CodecError, FramingError, SettingsStoreError)):
                    rpc(34032, 1, ack, {'id': 33001, 'is_pay': 1})
                self.assertEqual(plan._settings_store.backend.revision, revision)
                self.assertEqual(game._next_server_index, sequence)
                game, _ = ns['auth'].authenticate(plan, session)
                init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                ack = init[-1].server_index
            first = rpc(34032, 1, ack, {'id': 33001, 'is_pay': 1})
            first_response = plan._codec.decode('p34_pb.sc_34033', first[-1].body)
            self.assertEqual(first_response['result'], 0)
            self.assertEqual(first_response['reward_list'], [{'id': 1, 'num': 1000}])
            clock[0] += 101
            expired = rpc(34030, 2, first[-1].server_index, {})
            self.assertEqual(plan._codec.decode('p34_pb.sc_34031', expired[-1].body)['pay_level'], 201)
            original_now = clock[0]
            next_week = passport.weekly_period_start(clock[0]) + 604800
            clock[0] = next_week
            revision = plan._settings_store.backend.revision
            sequence = game._next_server_index
            encode, frame_encode = plan._codec.encode, account.encode_server_frame
            def fail_body(name, value):
                if name == 'p34_pb.sc_34031':
                    raise CodecError('injected')
                return encode(name, value)
            def fail_frame(frame):
                if frame.command == 34031:
                    raise FramingError('injected')
                return frame_encode(frame)
            ack = expired[-1].server_index
            request_index = 3
            for failure in (patch.object(plan._codec, 'encode', side_effect=fail_body),
                            patch.object(account, 'encode_server_frame', side_effect=fail_frame),
                            patch.object(plan._settings_store.backend, 'commit', side_effect=StoreError('injected'))):
                with failure, self.assertRaises((InitializationError, CodecError, FramingError, SettingsStoreError)):
                    rpc(34030, request_index, ack, {})
                self.assertEqual(plan._settings_store.backend.revision, revision)
                self.assertEqual(game._next_server_index, sequence)
                clock[0] = original_now
                game, _ = ns['auth'].authenticate(plan, session)
                init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                ack, request_index, sequence = init[-1].server_index, 1, game._next_server_index
                clock[0] = next_week
            rollover = rpc(34030, request_index, ack, {})
            self.assertEqual(plan._codec.decode('p34_pb.sc_34031', rollover[-1].body).get('receive_info', []), [])
            self.assertIn(17023, [frame.command for frame in rollover])
            buy = rpc(34036, request_index + 1, rollover[-1].server_index, {'num': 1})
            self.assertEqual(plan._codec.decode('p34_pb.sc_34037', buy[-1].body)['result'], 0)
            second = rpc(34032, request_index + 2, buy[-1].server_index, {'id': 33001, 'is_pay': 0})
            self.assertEqual(plan._codec.decode('p34_pb.sc_34033', second[-1].body)['result'], 0)
            self.assertGreater(verify_reconstruction(plan._settings_store.backend)['commits'], 0)
            game.close(); plan._settings_store.close()
            ns['auth'].NOW = clock[0]
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            game, _ = ns['auth'].authenticate(plan, session)
            init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
            from v5_server.business.h09_history import HistoryView
            with patch.object(HistoryView, '__iter__', side_effect=AssertionError('full history read')):
                repeat = rpc(34032, 1, init[-1].server_index, {'id': 33001, 'is_pay': 0})
            self.assertEqual(plan._codec.decode('p34_pb.sc_34033', repeat[-1].body).get('reward_list', []), [])
            cold_revision = plan._settings_store.backend.revision
            plan._clock = lambda: original_now - 86400 * 30
            with patch.object(HistoryView, '__iter__', side_effect=AssertionError('full history read')):
                rollback = rpc(34030, 2, repeat[-1].server_index, {})
            status = plan._codec.decode('p34_pb.sc_34031', rollback[-1].body)
            self.assertEqual(status['pay_level'], 201)
            self.assertEqual(status.get('receive_info'), [{'id': 33001, 'is_pay': 0}])
            self.assertEqual(plan._settings_store.backend.revision, cold_revision)
        finally:
            plan._settings_store.close()


if __name__ == "__main__":
    unittest.main()
