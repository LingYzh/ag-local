"""Synthetic tests of the isolated local draw policy, not native gameplay."""
import unittest

from v5_server.business import h09_draw_rules as rules


class FixedRng:
    def __init__(self, value):
        self.value = value

    def random(self):
        return self.value

    def choice(self, values):
        return values[0]


class DrawPolicyTests(unittest.TestCase):
    def test_cost_is_configured_and_funded(self):
        self.assertTrue(rules.valid_cost(5030601, 10, {"id": 62, "num": 10}, 10))
        for cost, balance in (({"id": 62, "num": 10}, 9),
                              ({"id": 5, "num": 10}, 10),
                              ({"id": 62, "num": 1}, 10),
                              ({"id": 62, "num": 10, "extra": 1}, 10)):
            self.assertFalse(rules.valid_cost(5030601, 10, cost, balance))

    def test_pity_boundaries_and_ten_pull_sr(self):
        self.assertEqual(rules.ssr_probability("hero_precision_90", 80), 0.016)
        self.assertEqual(rules.ssr_probability("hero_precision_90", 90), 1)
        self.assertEqual(rules.ssr_probability("hero_precision_70", 70), 1)
        rows, state = rules.sample(5030301, 1054,
                                   {"since_ssr": 0, "since_sr": 0,
                                    "up_guaranteed": False}, 10, FixedRng(0.999))
        self.assertEqual([r["rarity"] for r in rows], [3] * 9 + [4])
        self.assertEqual(state["since_sr"], 0)

    def test_off_target_guarantees_following_up(self):
        state = {"since_ssr": 69, "since_sr": 0, "up_guaranteed": False}
        rows, state = rules.sample(5030301, 1054, state, 1, FixedRng(0.9))
        self.assertNotEqual(rows[0]["id"], 1054)
        self.assertTrue(state["up_guaranteed"])
        state["since_ssr"] = 69
        rows, state = rules.sample(5030301, 1054, state, 1, FixedRng(0.9))
        self.assertEqual(rows[0]["id"], 1054)
        self.assertFalse(state["up_guaranteed"])

    def test_servant_pool_selects_matching_pair(self):
        state = {"since_ssr": 0, "since_sr": 9, "up_guaranteed": False}
        rows, _ = rules.sample(10002, 2590000, state, 1, FixedRng(0.9))
        self.assertEqual(rows, [{"id": 2490001, "rarity": 4, "rebate": 20}])

    def test_replay_uses_persisted_rows_and_rejects_pity_tampering(self):
        initial = {"since_ssr": 60, "since_sr": 0, "up_guaranteed": False}
        rows, expected = rules.sample(5030301, 1054, initial, 10, FixedRng(0.999))
        self.assertEqual(rules.replay(5030301, 1054, initial, rows), expected)
        rows[-1] = {"id": 2310001, "rarity": 3, "rebate": 10}
        with self.assertRaisesRegex(ValueError, "draw-ssr-pity-violated"):
            rules.replay(5030301, 1054, initial, rows)

    def test_large_history_only_fetches_bounded_keys(self):
        class IndexedHistory:
            def get_many(self, keys):
                self.keys = keys
                return [{"item": {"id": 2310001, "num": 1}, "draw_timestamp": 1}
                        for _ in keys]
        group = "hero_precision_70"
        for size in (1000, 10000, 100000):
            history = IndexedHistory()
            rows = rules.history_page(history, {group: size}, group)
            self.assertEqual(len(rows), 100)
            self.assertEqual(len(history.keys), 100)
            self.assertEqual(history.keys[-1], rules.history_key(group, size))

    def test_sql_history_pages_read_at_most_100_indexed_rows(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from test_h09_sqlite_store import fixture, SCHEMA, BINDING
        from v5_server.business.h09_sqlite_store import SQLiteStateStore, import_validated_legacy, canonical
        group = 'hero_precision_70'
        value = {'item': {'id': 2310001, 'num': 1}, 'draw_timestamp': 1}
        with TemporaryDirectory() as tmp:
            for count in (1000, 10000, 100000):
                path = Path(tmp) / f'{count}.sqlite3'
                state = fixture(count=0)
                entries = [(rules.history_key(group, i), value) for i in range(1, count + 1)]
                import_validated_legacy(path, schema_sql=SCHEMA, state=state, original_json=canonical(state),
                    save_id='fixture-save', binding=BINDING, domains={},
                    indexes=[{'namespace': rules.HISTORY_NAMESPACE, 'kind': 'map', 'entries': entries}])
                with SQLiteStateStore(path, binding=BINDING, save_id='fixture-save') as store:
                    queries = []
                    store._conn.set_trace_callback(queries.append)
                    index = store.index_map(rules.HISTORY_NAMESPACE)
                    rows = rules.history_page(index, {group: count}, group)
                    self.assertEqual(len(rows), 100)
                    reads = [q for q in queries if 'FROM index_entries' in q]
                    self.assertEqual(len(reads), 1)
                    self.assertIn('item_key IN (', reads[0])
                    self.assertEqual(reads[0].count(group + ':'), 100)
                    for sequence in range(count - 99, count + 1):
                        self.assertIn(rules.history_key(group, sequence), reads[0])
                    self.assertEqual(store.metrics['history_rows_read'], 0)
                    from test_h08_item_grants import _own, _values, _NOW
                    provider = {'draw_info_list': [{'id': 5030301, 'ssr_draw_times': 0,
                        'up': 1054, 'up_times': 1, 'is_new': 0}]}
                    tx = {'kind': 'draw_execute', 'target_id': 5030301, 'items': [], 'timestamp': _NOW,
                          'request': {'intent_id': 'a' * 32, 'policy': rules.POLICY, 'up': 1054,
                                      'cost': {'id': 38, 'num': 1},
                                      'rows': [{'id': 2310001, 'rarity': 3, 'rebate': 10}],
                                      'servant_uids': [1]}}
                    groups = {group: {'since_ssr': 0, 'since_sr': 0,
                                      'up_guaranteed': False, 'legacy_baseline_pool': 5030301}}
                    queries.clear()
                    candidate = rules.project_draw(provider, groups, {group: count}, index, None,
                                                   _own(), _values(), tx)
                    self.assertEqual(candidate['counts'][group], count + 1)
                    reads = [q for q in queries if 'FROM index_entries' in q]
                    self.assertLessEqual(len(reads), 2)
                    self.assertEqual(store.metrics['history_rows_read'], 0)

    def test_settlement_first_then_duplicate_and_servant(self):
        from test_h08_item_grants import _own, _values, _NOW
        rows = ([{"id": 1066, "rarity": 5, "rebate": 100}] * 2
                + [{"id": 2310001, "rarity": 3, "rebate": 10}] * 8)
        own, values = _own(), _values()
        result = rules.settle(own, values, rows, _NOW, list(range(1, 9)))
        self.assertEqual(own["hero_info_list"], [])
        self.assertEqual(result["items"][1]["convert_from"], {"id": 1066, "num": 1})
        self.assertEqual(next(x for x in result["own"]["piece_list"] if x["id"] == 1066)["num"], 32)
        self.assertEqual(len(result["provider_updates"][46011]["servant_list"]), 8)
        self.assertEqual(result["wallet_rewards"][36], 280)

    def test_locked_first_acquisition_and_max_rank_duplicate(self):
        from test_h08_item_grants import _own, _values, _NOW
        from v5_server.business.h08_item_grants import _locked_hero_row
        own = _own()
        locked = _locked_hero_row(1066)
        locked['hero_base_info']['exp'] = 77
        own['hero_info_list'].append(locked)
        row = [{'id': 1066, 'rarity': 5, 'rebate': 100}]
        first = rules.settle(own, _values(), row, _NOW, [])
        hero = first['own']['hero_info_list'][0]
        self.assertEqual((hero['unlock'], hero['hero_base_info']['exp']), (1, 77))
        hero['hero_base_info']['star'] = 6
        duplicate = rules.settle(first['own'], _values(), row, _NOW, [])
        self.assertEqual(duplicate['items'][0]['id'], 11066)
        self.assertEqual(duplicate['items'][0]['num'], 30)

    def test_first_pool_establishes_shared_baseline_and_preserves_other_up(self):
        from test_h08_item_grants import _own, _values, _NOW
        provider = {"draw_info_list": [
            {"id": 3000801, "ssr_draw_times": 30, "up": 1028, "up_times": 1, "is_new": 0},
            {"id": 4080101, "ssr_draw_times": 6, "up": 0, "up_times": 0, "is_new": 0},
            {"id": 5030301, "ssr_draw_times": 9, "up": 1054, "up_times": 1, "is_new": 0}]}
        state = {"since_ssr": 30, "since_sr": 0, "up_guaranteed": False}
        rows, _ = rules.sample(3000801, 1028, state, 1, FixedRng(0.999))
        transaction = {"kind": "draw_execute", "target_id": 3000801, "items": [],
                       "timestamp": _NOW, "request": {"intent_id": "a" * 32, "policy": rules.POLICY, "up": 1028,
                       "cost": {"id": 5, "num": 1}, "rows": rows, "servant_uids": [1]}}
        result = rules.project_draw(provider, {}, {}, {}, None, _own(), _values(), transaction)
        self.assertEqual([x["ssr_draw_times"] for x in result["provider"]["draw_info_list"]], [31, 31, 9])
        self.assertEqual(result["provider"]["draw_info_list"][1]["up"], 0)
        self.assertEqual(result["groups"]["hero_standard_70"]["legacy_baseline_pool"], 3000801)
        self.assertEqual(result["counts"]["hero_standard_70"], 1)
        self.assertEqual(provider["draw_info_list"][1]["ssr_draw_times"], 6)

    def test_projector_records_pending_with_assets_and_confirmation(self):
        from test_h08_item_grants import _own, _values, _NOW
        from v5_server.business.h08_draw_queries import Projector
        values = _values()
        values[15009]["currency_list"].append({"id": 5, "num": 2, "time_valid": 0})
        values[16015] = {"draw_info_list": [
            {"id": 3000801, "ssr_draw_times": 30, "up": 1028, "up_times": 1, "is_new": 0}]}
        rows = [{"id": 2310001, "rarity": 3, "rebate": 10}]
        tx = {"kind": "draw_execute", "target_id": 3000801, "items": [],
              "timestamp": _NOW, "request": {"intent_id": "a" * 32, "policy": rules.POLICY, "up": 1028,
              "cost": {"id": 5, "num": 1}, "rows": rows, "servant_uids": [1]}}
        projector, own, balances, sources = Projector(values), _own(), {5: 2}, {5: 15009}
        projector.apply(tx, own, values, balances, sources)
        self.assertEqual(balances, {5: 1, 36: 10})
        self.assertEqual(projector._draw_pending["response"]["item"], [{"id": 2310001, "num": 1}])
        self.assertTrue(projector._draw_pending["notifications"])
        confirm = {"kind": "draw_confirm", "target_id": 3000801, "items": [],
                   "timestamp": _NOW, "request": {"intent_id": "a" * 32}}
        projector.apply(confirm, own, values, balances, sources)
        self.assertIsNone(projector._draw_pending)
        self.assertEqual(balances[5], 1)

    def test_recovery_rebases_wallet_fragment_and_removed_servant(self):
        from v5_server.business.h08_draw_queries import _refresh_pending_notifications
        notes = [[17023, 'p17_pb.sc_17023', {'normal_items': [
            {'id': 5, 'num': 1}, {'id': 11066, 'num': 30}],
            'weapon_list': [{'uid': 9, 'item': {'id': 2310001, 'num': 1}}]}]]
        own = {'hero_info_list': [], 'piece_list': [{'id': 1066, 'num': 12}]}
        rebuilt = _refresh_pending_notifications(notes, own, {5: 7}, {46011: {'servant_list': []}})
        self.assertEqual([x['num'] for x in rebuilt[0][2]['normal_items']], [7, 12])
        self.assertEqual(rebuilt[0][2]['weapon_list'][0]['item']['num'], 0)

    def test_draw_achievement_events_add_only_new_results(self):
        from test_h08_achievement import _hall_provider
        from v5_server.business.h08_achievement import Projector
        source = _hall_provider(ready={14801: 40, 13501: 0})
        projector = Projector({53001: source})
        rows = [{'id': 2510000, 'rarity': 5, 'rebate': 100}]
        projector.observe_draw(rows, 1_793_000_000)
        current = {r['id']: r for r in projector._provider['achievement_list']}
        self.assertEqual(current[14801]['progress'], 41)
        self.assertEqual(current[13501]['progress'], 1)
        self.assertEqual(current[13601]['progress'], 1)

    def test_retransmission_rejects_changed_body_or_index(self):
        from v5_server.business.h08_draw_queries import handle_draw_retransmission
        from v5_server.network.framing import ClientFrame
        class Connection:
            _draw_request_cache = (7, b'original')
            def _reject(self, _command, code):
                raise ValueError(code)
        for frame in (ClientFrame(16010, 7, 0, b'other', 8),
                      ClientFrame(16010, 8, 0, b'original', 8)):
            with self.assertRaisesRegex(ValueError, 'invalid-owned-rpc-request-index'):
                handle_draw_retransmission(Connection(), frame)

    def test_synthetic_full_sql_rpc_and_ack_confirmation(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from v5_server.business import h07_account_snapshot as fresh
        from v5_server.network.framing import ClientFrame
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'draw_qa_fixture'}
        exec(compile(source, 'draw_qa_fixture', 'exec'), ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup)
        ns['OUT'] = Path(temp.name)
        previous_now = ns['auth'].NOW
        self.addCleanup(setattr, ns['auth'], 'NOW', previous_now)
        ns['auth'].NOW = ns['NOW']
        original = fresh._build_fresh_save
        def fixture(*args, **kwargs):
            built = original(*args, **kwargs)
            for record in built['seed']['records']:
                if record['command'] == 15009:
                    wallet = record['values']['currency_list']
                    matches = [row for row in wallet if row['id'] == 38]
                    if matches:
                        matches[0]['num'] = 13
                    else:
                        wallet.append({'id': 38, 'num': 13})
                if record['command'] == 16015:
                    next(row for row in record['values']['draw_info_list'] if row['id'] == 5030301)['up'] = 1054
                if record['command'] == 53001:
                    self.assertEqual(len(record['values']['achievement_list']), 478)
                    self.assertTrue(all(row['progress'] == 0 and row['complete_flag'] == 0
                                        and row['achieve_time'] == 0
                                        for row in record['values']['achievement_list']))
                    # Synthetic threshold fixture; never applied to a real save.
                    next(row for row in record['values']['achievement_list'] if row['id'] == 14801)['progress'] = 99
            seed_hash = fresh.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = seed_hash
            if 'backhome_details' in built['navigation']:
                built['navigation']['backhome_details']['seed_sha256'] = seed_hash
            built['progression']['seed_sha256'] = seed_hash
            return built
        with patch.object(fresh, '_build_fresh_save', side_effect=fixture):
            path, _, inputs, config = ns['prepare'](True)
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            try:
                game, _broker = ns['auth'].authenticate(plan, session)
                init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                request = {'type': 1, 'pool': 5030301, 'cost': {'id': 38, 'num': 1}}
                body = plan._codec.encode('p16_pb.cs_16010', request)
                achievement_projector = plan._sqlite_runtime.role_state['gear_projectors'].get(53001)
                achievement_before = (99 if achievement_projector is None else next(
                    (r['progress'] for r in achievement_projector._provider['achievement_list']
                     if r['id'] == 14801), 0))
                from v5_server.network.codec import CodecError
                from v5_server.network.framing import FramingError
                from v5_server.business.h09_sqlite_store import StoreError
                from v5_server.business.h07_initialization import InitializationError
                from v5_server.business.h07_settings_store import SettingsStoreError
                before_revision = plan._settings_store.backend.revision
                for denied in ({'type': 1, 'pool': 5030301, 'cost': {'id': 5, 'num': 1}},
                               {'type': 10, 'pool': 5030301, 'cost': {'id': 62, 'num': 10}}):
                    denied_body = plan._codec.encode('p16_pb.cs_16010', denied)
                    response = game.handle(ClientFrame(16010, 1, 0, denied_body, 8))
                    self.assertEqual(plan._codec.decode('p16_pb.sc_16011', response[-1].body)['result'], 2)
                    self.assertEqual(plan._settings_store.backend.revision, before_revision)
                    game.responses_sent(response); game.close()
                    game, _broker = ns['auth'].authenticate(plan, session)
                    init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                class BadLastRng(FixedRng):
                    def __init__(self):
                        super().__init__(0.999)
                        self.choices = 0
                    def choice(self, values):
                        self.choices += 1
                        return 9999999 if self.choices == 10 else values[0]
                broken_body = plan._codec.encode('p16_pb.cs_16010',
                    {'type': 10, 'pool': 5030301, 'cost': {'id': 38, 'num': 10}})
                with patch('secrets.SystemRandom', return_value=BadLastRng()):
                    with self.assertRaises(InitializationError):
                        game.handle(ClientFrame(16010, 1, 0, broken_body, 8))
                self.assertEqual(plan._settings_store.backend.revision, before_revision)
                game.close()
                game, _broker = ns['auth'].authenticate(plan, session)
                init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                original_encode = plan._codec.encode
                def fail_body(name, value):
                    if name == 'p16_pb.sc_16011':
                        raise CodecError('injected-draw-body')
                    return original_encode(name, value)
                original_frame = fresh.encode_server_frame
                def fail_frame(outbound):
                    if outbound.command == 16011:
                        raise FramingError('injected-draw-frame')
                    return original_frame(outbound)
                for context in (patch.object(plan._codec, 'encode', side_effect=fail_body),
                                patch.object(fresh, 'encode_server_frame', side_effect=fail_frame),
                                patch.object(plan._settings_store.backend, 'commit',
                                             side_effect=StoreError('sqlite-save-injected'))):
                    with context, patch('secrets.SystemRandom', return_value=FixedRng(0.999)):
                        try:
                            failed = game.handle(ClientFrame(16010, 1, 0, body, 8))
                        except (InitializationError, CodecError, FramingError, SettingsStoreError):
                            failed = ()
                        if failed:
                            self.assertEqual(plan._codec.decode('p16_pb.sc_16011', failed[-1].body)['result'], 2)
                    self.assertEqual(plan._settings_store.backend.revision, before_revision)
                    game.close()
                    game, _broker = ns['auth'].authenticate(plan, session)
                    init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                with patch('secrets.SystemRandom', return_value=FixedRng(0.999)):
                    result = game.handle(ClientFrame(16010, 1, 0, body, 8))
                game.responses_sent(result)
                response = plan._codec.decode('p16_pb.sc_16011', result[-1].body)
                self.assertEqual(response['result'], 0)
                self.assertEqual(len(response['item']), 1)
                self.assertIn(53003, [frame.command for frame in result])
                self.assertEqual(plan._settings_store.backend.revision, 2)
                self.assertIsNotNone(plan._sqlite_runtime.role_state['gear_projectors'][16015]._draw_pending)
                with patch('secrets.SystemRandom', side_effect=AssertionError('retry must not sample')):
                    retry = game.handle(ClientFrame(16010, 1, 0, body, 8))
                game.responses_sent(retry)
                self.assertEqual(plan._codec.decode('p16_pb.sc_16011', retry[-1].body), response)
                self.assertEqual(plan._settings_store.backend.revision, 2)
                game.close()
                plan._settings_store.close()
                plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
                game, _broker = ns['auth'].authenticate(plan, session)
                init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                wrong = plan._codec.encode('p16_pb.cs_16010',
                    {'type': 10, 'pool': 5030301, 'cost': {'id': 38, 'num': 10}})
                denied = game.handle(ClientFrame(16010, 1, 0, wrong, 8)); game.responses_sent(denied)
                self.assertEqual(plan._codec.decode('p16_pb.sc_16011', denied[-1].body)['result'], 2)
                self.assertEqual(plan._settings_store.backend.revision, 2)
                with patch('secrets.SystemRandom', side_effect=AssertionError('recovery must not sample')):
                    recovered = game.handle(ClientFrame(16010, 2, denied[-1].server_index, body, 8))
                game.responses_sent(recovered)
                self.assertEqual(plan._codec.decode('p16_pb.sc_16011', recovered[-1].body), response)
                self.assertEqual(plan._settings_store.backend.revision, 2)
                heartbeat = plan._codec.encode('p10_pb.cs_10050', {'need_request': 1})
                with patch.object(plan._settings_store.backend, 'commit',
                                  side_effect=StoreError('sqlite-save-injected-confirm')):
                    with self.assertRaises(InitializationError):
                        game.handle(ClientFrame(10050, 0, recovered[-1].server_index, heartbeat, 8))
                self.assertEqual(plan._settings_store.backend.revision, 2)
                game.close()
                game, _broker = ns['auth'].authenticate(plan, session)
                init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                with patch('secrets.SystemRandom', side_effect=AssertionError('recovery must not sample')):
                    recovered = game.handle(ClientFrame(16010, 1, 0, body, 8))
                game.responses_sent(recovered)
                ack = game.handle(ClientFrame(10050, 0, recovered[-1].server_index, heartbeat, 8))
                game.responses_sent(ack)
                self.assertIsNone(plan._sqlite_runtime.role_state['gear_projectors'][16015]._draw_pending)
                self.assertEqual(plan._settings_store.backend.revision, 3)
                claim_body = plan._codec.encode('p53_pb.cs_53004', {'id': [14801]})
                claim = game.handle(ClientFrame(53004, 2, ack[-1].server_index, claim_body, 8))
                game.responses_sent(claim)
                self.assertEqual(plan._codec.decode('p53_pb.sc_53005', claim[-1].body)['result'], 0)
                history_body = plan._codec.encode('p16_pb.cs_16012', {'id': 5030301})
                history = game.handle(ClientFrame(16012, 3, claim[-1].server_index, history_body, 8))
                game.responses_sent(history)
                decoded = plan._codec.decode('p16_pb.sc_16013', history[-1].body)
                self.assertEqual(len(decoded['draw_record_list']), 1)
                with patch('secrets.SystemRandom', return_value=FixedRng(0.999)):
                    second = game.handle(ClientFrame(16010, 4, history[-1].server_index, body, 8))
                game.responses_sent(second)
                self.assertEqual(plan._codec.decode('p16_pb.sc_16011', second[-1].body)['result'], 0)
                self.assertEqual(plan._settings_store.backend.revision, 5)
                self.assertEqual(plan._sqlite_runtime.role_state['balances'][38], 11)
                ack2 = game.handle(ClientFrame(10050, 0, second[-1].server_index, heartbeat, 8))
                game.responses_sent(ack2)
                ten_body = plan._codec.encode('p16_pb.cs_16010',
                    {'type': 10, 'pool': 5030301, 'cost': {'id': 38, 'num': 10}})
                with patch('secrets.SystemRandom', return_value=FixedRng(0.999)):
                    ten = game.handle(ClientFrame(16010, 5, ack2[-1].server_index, ten_body, 8))
                ten_response = plan._codec.decode('p16_pb.sc_16011', ten[-1].body)
                self.assertEqual(ten_response['result'], 0)
                self.assertEqual(len(ten_response['item']), 10)
                self.assertEqual(plan._sqlite_runtime.role_state['balances'][38], 1)
                achievement_after = next(r['progress'] for r in
                    plan._sqlite_runtime.role_state['gear_projectors'][53001]._provider['achievement_list']
                    if r['id'] == 14801)
                self.assertEqual(achievement_after, achievement_before + 12)
                from v5_server.business.h09_confirmed_effects import verify_reconstruction
                with patch('secrets.SystemRandom', side_effect=AssertionError('reconstruction must not sample')):
                    self.assertGreater(verify_reconstruction(plan._settings_store.backend)['commits'], 0)
                game.responses_sent(ten)
                ack3 = game.handle(ClientFrame(10050, 0, ten[-1].server_index, heartbeat, 8))
                game.responses_sent(ack3)
                before_rollback = plan._settings_store.backend.revision
                plan._clock = lambda: ns['NOW'] - 1
                with patch('secrets.SystemRandom', return_value=FixedRng(0.999)):
                    try:
                        refused = game.handle(ClientFrame(16010, 6, ack3[-1].server_index, body, 8))
                    except InitializationError:
                        refused = ()
                    if refused:
                        self.assertEqual(plan._codec.decode('p16_pb.sc_16011', refused[-1].body)['result'], 2)
                self.assertEqual(plan._settings_store.backend.revision, before_rollback)
                self.assertEqual(plan._sqlite_runtime.role_state['balances'][38], 1)
            finally:
                plan._settings_store.close()


if __name__ == "__main__":
    unittest.main()
