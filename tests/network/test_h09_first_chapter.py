"""First chapter instance reward through a synthetic isolated SQLite account."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest


class FirstChapterSqlTests(unittest.TestCase):
    def test_story_equipment_commit_reconstruct_and_retry(self):
        from v5_server.business import h07_account_snapshot as fresh
        from v5_server.business.h09_confirmed_effects import verify_reconstruction
        from v5_server.network.framing import ClientFrame
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'first_chapter_qa_fixture'}
        exec(compile(source, 'first_chapter_qa_fixture', 'exec'), ns)
        original = fresh._build_fresh_save
        def prepared(*args, **kwargs):
            built = original(*args, **kwargs)
            chapters = next(r['values']['user_chapter_list'] for r in built['seed']['records'] if r['command'] == 24009)
            chapters.extend({'id': stage, 'clear_times': 1, 'star_list': [1, 0, 0]}
                            for stage in range(1030101, 1030105))
            chapters.append({'id': 1030108, 'clear_times': 1, 'star_list': [1, 1, 1]})
            digest = fresh.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = digest
            if 'backhome_details' in built['navigation']:
                built['navigation']['backhome_details']['seed_sha256'] = digest
            built['progression']['seed_sha256'] = digest
            return built
        previous = ns['auth'].NOW
        self.addCleanup(setattr, ns['auth'], 'NOW', previous)
        ns['auth'].NOW = ns['NOW']
        with TemporaryDirectory() as directory, patch.object(fresh, '_build_fresh_save', side_effect=prepared):
            ns['OUT'] = Path(directory)
            path, _, inputs, config = ns['prepare'](True)
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            try:
                game, _broker = ns['auth'].authenticate(plan, session)
                frames = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(frames)
                from v5_server.business.h08_battle_session import BattleSessions
                plan._battle_sessions = BattleSessions(lambda owner: owner is game)
                plan._battle_udp_port = 38004
                from v5_server.business import h08_seizure_battle as battle, h08_story_replay as story
                current = battle._projection(plan, plan._settings_store.snapshot(), ns['NOW'])
                self.assertTrue(story.can_enter_battle(current, 1030105), current[24009])
                candidate = story.make_mainline_transaction(current, 1030105, 1, 1, 0, 0, ns['NOW'])
                story.Projector(current).preview(candidate, current[14009], current)
                def request(command, index, payload):
                    body = plan._codec.encode(f'p{command // 1000}_pb.cs_{command}', payload)
                    result = game.handle(ClientFrame(command, index, 0, body, 8)); game.responses_sent(result)
                    return result
                entered = request(54034, 1, {'stage_id': 1030105})
                first = plan._codec.decode('p54_pb.sc_54035', entered[-1].body)['battle_id']
                story_reply = request(12002, 2, {'story_id': 103010501})
                self.assertEqual(plan._codec.decode('p12_pb.sc_12003', story_reply[-1].body)['result'], 0)
                self.assertEqual(plan._codec.decode('p54_pb.sc_54033',
                    request(54032, 3, {'battle_id': first})[-1].body)['result'], 0)
                entered = request(54034, 4, {'stage_id': 1030106})
                entry = plan._codec.decode('p54_pb.sc_54035', entered[-1].body)
                self.assertEqual(entry.get('result'), 0, entry)
                battle_id = entry['battle_id']
                story_reply = request(12002, 5, {'story_id': 103010601})
                self.assertEqual(plan._codec.decode('p12_pb.sc_12003', story_reply[-1].body)['result'], 0)
                before = plan._settings_store.backend.revision
                from v5_server.network.codec import CodecError
                original_encode = plan._codec.encode
                def fail_reward(message, payload):
                    if message == 'p17_pb.sc_17023':
                        raise CodecError('injected-reward-encoding')
                    return original_encode(message, payload)
                with patch.object(plan._codec, 'encode', side_effect=fail_reward):
                    failed = request(54032, 6, {'battle_id': battle_id})
                self.assertEqual(plan._codec.decode('p54_pb.sc_54033', failed[-1].body)['result'], 2)
                self.assertEqual(plan._settings_store.backend.revision, before)
                from v5_server.business.h09_sqlite_store import StoreError
                with patch.object(plan._settings_store.backend, 'commit', side_effect=StoreError('injected-sql')):
                    failed_sql = request(54032, 7, {'battle_id': battle_id})
                self.assertEqual(plan._codec.decode('p54_pb.sc_54033', failed_sql[-1].body)['result'], 2)
                self.assertEqual(plan._settings_store.backend.revision, before)
                settled = request(54032, 8, {'battle_id': battle_id})
                self.assertIn(17023, [f.command for f in settled])
                self.assertEqual(plan._settings_store.backend.revision, before + 1)
                row = plan._settings_store.backend._conn.execute(
                    "SELECT count(*) FROM claim_receipts WHERE family='mainline_instance_reward'").fetchone()
                self.assertEqual(row[0], 1)
                revision = plan._settings_store.backend.revision
                request(54032, 9, {'battle_id': battle_id})
                self.assertEqual(plan._settings_store.backend.revision, revision)
                entered = request(54034, 10, {'stage_id': 1030107})
                last = plan._codec.decode('p54_pb.sc_54035', entered[-1].body)['battle_id']
                story_reply = request(12002, 11, {'story_id': 103010701})
                self.assertEqual(plan._codec.decode('p12_pb.sc_12003', story_reply[-1].body)['result'], 0)
                self.assertEqual(plan._codec.decode('p54_pb.sc_54033',
                    request(54032, 12, {'battle_id': last})[-1].body)['result'], 0)
                values = battle._projection(plan, plan._settings_store.snapshot(), ns['NOW'])
                hero = next(row['hero_base_info']['id'] for row in values[14009]['hero_info_list']
                            if row.get('unlock') == 1)
                mimir_id = next(iter(values[50001]['unlock_kernel_chip']), 0)
                from v5_server.business.h07_chips import mimir_loadout_for_kernel
                chips = mimir_loadout_for_kernel(values, mimir_id) or []
                common = {'type': 1, 'dest': 1030109, 'activity_id': 0, 'battle_times': 1,
                          'battle_vs': 305, 'cooperate_unique_skill_id': 0,
                          'cooperate_unique_skill_level': 0,
                          'hero_list': [{'hero_id': hero, 'hero_type': 1, 'owner_id': session.user_id}],
                          'mimir_info': [{'mimir_id': mimir_id, 'chip_list': chips,
                                          'hero_id': 0, 'hero_chip_list': []}]}
                entered = request(54030, 13, {'common_info': common, 'is_restarted_battle': 0})
                self.assertEqual(plan._codec.decode('p54_pb.sc_54031', entered[0].body)['result'], 0)
                running = plan._battle_sessions.current()
                from v5_server.network.battle_report import PrologueReport
                peer = ('127.0.0.1', 24000)
                plan._battle_sessions.ready(peer, session.user_id, running.battle_id)
                plan._battle_sessions.accept_report(peer, PrologueReport(
                    running.battle_id, session.user_id, 1, 100000, (24, 34), (9997, 1), 0))
                result = request(54032, 14, {'battle_id': running.battle_id})
                self.assertEqual(plan._codec.decode('p54_pb.sc_54033', result[-1].body)['result'], 0)
                for index, order in enumerate((1, 2, 3), 15):
                    body = plan._codec.encode('p24_pb.cs_24014', {'id': 10301, 'treasure_id': order})
                    claimed = game.handle(ClientFrame(24014, index, 0, body, 8)); game.responses_sent(claimed)
                    reply = next(f for f in claimed if f.command == 24015)
                    self.assertEqual(plan._codec.decode('p24_pb.sc_24015', reply.body)['result'], 0)
                revision = plan._settings_store.backend.revision
                repeated = game.handle(ClientFrame(24014, 18, 0, body, 8)); game.responses_sent(repeated)
                reply = next(f for f in repeated if f.command == 24015)
                self.assertNotEqual(plan._codec.decode('p24_pb.sc_24015', reply.body)['result'], 0)
                self.assertEqual(plan._settings_store.backend.revision, revision)
                self.assertGreaterEqual(verify_reconstruction(plan._settings_store.backend)['commits'], 1)
                game.close()
            finally:
                plan.close()
            cold, cold_session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            try:
                game, _broker = ns['auth'].authenticate(cold, cold_session)
                frames = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(frames)
                equips = next(cold._codec.decode('p13_pb.sc_13009', f.body)['equip_list']
                              for f in frames if f.command == 13009)
                self.assertEqual(sum(e['prefab_id'] == 410029 for e in equips), 1)
                claims = next(cold._codec.decode('p24_pb.sc_24017', f.body)['gain_list']
                              for f in frames if f.command == 24017)
                chapter = next(row for row in claims if row['id'] == 10301)
                self.assertEqual([r['is_received'] for r in chapter['reward_list']], [1, 1, 1])
                self.assertGreaterEqual(verify_reconstruction(cold._settings_store.backend)['commits'], 1)
                game.close()
            finally:
                cold.close()

    def test_chapter_three_story_sqlite_retry_idempotence_and_cold_replay(self):
        from v5_server.business import h07_account_snapshot as fresh
        from v5_server.network.codec import CodecError
        from v5_server.network.framing import ClientFrame
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'chapter_three_story_sql_fixture'}
        exec(compile(source, 'chapter_three_story_sql_fixture', 'exec'), ns)
        original = fresh._build_fresh_save

        def prepared(*args, **kwargs):
            built = original(*args, **kwargs)
            chapters = next(row['values']['user_chapter_list'] for row in built['seed']['records']
                            if row['command'] == 24009)
            chapters.append({'id': 1030305, 'clear_times': 1, 'star_list': [1, 1, 1]})
            digest = fresh.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = digest
            if 'backhome_details' in built['navigation']:
                built['navigation']['backhome_details']['seed_sha256'] = digest
            built['progression']['seed_sha256'] = digest
            return built

        previous = ns['auth'].NOW
        self.addCleanup(setattr, ns['auth'], 'NOW', previous)
        ns['auth'].NOW = ns['NOW']

        def item_balance(balances, item_id):
            return balances.get(item_id, 0)

        with TemporaryDirectory() as directory, patch.object(fresh, '_build_fresh_save', side_effect=prepared):
            ns['OUT'] = Path(directory)
            path, _, inputs, config = ns['prepare'](True)
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            try:
                game, _broker = ns['auth'].authenticate(plan, session)
                frames = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(frames)
                from v5_server.business.h08_battle_session import BattleSessions
                from v5_server.business import h08_seizure_battle as battle, h08_story_replay as story
                plan._battle_sessions = BattleSessions(lambda owner: owner is game)
                values, before_balances, before_sources = battle._account_state(
                    plan, plan._settings_store.snapshot(), ns['NOW'],
                )
                self.assertTrue(story.can_enter_battle(values, 1030306))
                self.assertIsNone(story.make_mainline_transaction(values, 1030305, 1, 1, 0, 0, ns['NOW']))
                before_currency = item_balance(before_balances, 1)
                self.assertEqual(before_sources[1], 15009)

                def request(command, index, payload):
                    body = plan._codec.encode(f'p{command // 1000}_pb.cs_{command}', payload)
                    result = game.handle(ClientFrame(command, index, 0, body, 8))
                    game.responses_sent(result)
                    return result

                entered = request(54034, 1, {'stage_id': 1030306, 'activity_id': 0})
                entry = plan._codec.decode('p54_pb.sc_54035', entered[-1].body)
                self.assertEqual(entry['result'], 0)
                revision = plan._settings_store.backend.revision
                original_encode = plan._codec.encode

                def fail_clear(message, payload):
                    if message == 'p54_pb.sc_54033' and payload.get('result') == 0:
                        raise CodecError('injected-1030306-clear-encoding')
                    return original_encode(message, payload)

                with patch.object(plan._codec, 'encode', side_effect=fail_clear):
                    failed = request(54032, 2, {'battle_id': entry['battle_id']})
                self.assertEqual(plan._codec.decode('p54_pb.sc_54033', failed[-1].body)['result'], 2)
                self.assertEqual(plan._settings_store.backend.revision, revision)

                settled = request(54032, 3, {'battle_id': entry['battle_id']})
                result = plan._codec.decode('p54_pb.sc_54033', settled[-1].body)
                self.assertEqual(result['result'], 0)
                self.assertEqual(result['battle_result']['all_drop_list'][0]['gain_list'],
                                 [{'id': 1, 'num': 50}])
                self.assertEqual(plan._settings_store.backend.revision, revision + 1)
                transaction = plan._settings_store.snapshot()['role_transactions'][-1]
                self.assertEqual(transaction['kind'], 'chapter_mainline_clear')
                self.assertTrue(transaction['request']['first_clear'])
                after, after_balances, after_sources = battle._account_state(
                    plan, plan._settings_store.snapshot(), ns['NOW'],
                )
                self.assertEqual(story.battle_progress(after[24009], 1030306),
                                 {'id': 1030306, 'clear_times': 1, 'star_list': [1, 0, 0]})
                self.assertEqual(item_balance(after_balances, 1), before_currency + 50)
                self.assertEqual(after_sources[1], 15009)
                wallet_pushes = [plan._codec.decode('p17_pb.sc_17023', frame.body)
                                 for frame in settled if frame.command == 17023]
                self.assertTrue(any({'id': 1, 'num': before_currency + 50} in push.get('normal_items', [])
                                    for push in wallet_pushes))
                request(54032, 4, {'battle_id': entry['battle_id']})
                self.assertEqual(plan._settings_store.backend.revision, revision + 1)
                game.close()
            finally:
                plan.close()

            cold, cold_session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            try:
                game, _broker = ns['auth'].authenticate(cold, cold_session)
                frames = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(frames)
                cold._battle_sessions = BattleSessions(lambda owner: owner is game)
                values, cold_balances, cold_sources = battle._account_state(
                    cold, cold._settings_store.snapshot(), ns['NOW'],
                )
                self.assertEqual(story.battle_progress(values[24009], 1030306),
                                 {'id': 1030306, 'clear_times': 1, 'star_list': [1, 0, 0]})
                self.assertEqual(item_balance(cold_balances, 1), before_currency + 50)
                self.assertEqual(cold_sources[1], 15009)

                def cold_request(command, index, payload):
                    body = cold._codec.encode(f'p{command // 1000}_pb.cs_{command}', payload)
                    result = game.handle(ClientFrame(command, index, 0, body, 8))
                    game.responses_sent(result)
                    return result

                entered = cold_request(54034, 1, {'stage_id': 1030306, 'activity_id': 0})
                entry = cold._codec.decode('p54_pb.sc_54035', entered[-1].body)
                replay = cold_request(54032, 2, {'battle_id': entry['battle_id']})
                result = cold._codec.decode('p54_pb.sc_54033', replay[-1].body)
                self.assertEqual(result['result'], 0)
                self.assertEqual(result['battle_result']['all_drop_list'][0].get('gain_list', []), [])
                values, cold_balances, cold_sources = battle._account_state(
                    cold, cold._settings_store.snapshot(), ns['NOW'],
                )
                self.assertEqual(story.battle_progress(values[24009], 1030306),
                                 {'id': 1030306, 'clear_times': 2, 'star_list': [1, 0, 0]})
                self.assertEqual(item_balance(cold_balances, 1), before_currency + 50)
                self.assertEqual(cold_sources[1], 15009)
                from v5_server.business.h09_confirmed_effects import verify_reconstruction
                self.assertGreaterEqual(verify_reconstruction(cold._settings_store.backend)['commits'], 2)
                game.close()
            finally:
                cold.close()
