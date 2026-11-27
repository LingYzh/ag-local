"""Synthetic SQLite advance-101 identity and period rollover integration."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from v5_server.business import h07_account_snapshot as account, h08_weekly_mode_rules as weekly
from v5_server.network.framing import ClientFrame
from v5_server.network.codec import CodecError
from v5_server.business.h07_initialization import InitializationError


class Dream101SqlTests(TestCase):
    def test_normal_team_uses_existing_provider_and_owned_heroes(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'normal_team_fixture'}; exec(compile(source, 'normal_team_fixture', 'exec'), ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        old_now = ns['auth'].NOW; self.addCleanup(setattr, ns['auth'], 'NOW', old_now); ns['auth'].NOW = ns['NOW']
        original = account._build_fresh_save
        def fixture(*args, **kwargs):
            built = original(*args, **kwargs)
            menu = {'mode':1, 'next_refresh_time':weekly.period_bounds('dream', ns['NOW'])[1],
                    'difficulty_list':list(weekly.DIFFICULTY_LIST)}
            normal = {'area_id':3, 'use_times':0, 'receive_star_list':[], 'boss_challenge_list':[
                {'group_id':5009, 'finish_stage':0, 'used_heroes':[], 'last_heroes_cfg':[],
                 'star_info':[], 'unlock_timestamp':0}]}
            for command, value in ((45201, menu), (45001, normal)):
                built['seed']['records'].insert(-1, {'command':command, 'message':f'p45_pb.sc_{command}', 'values':value})
                built['plan']['items'].insert(-1, {'command':command, 'message':f'p45_pb.sc_{command}', 'provider':'snapshot'})
            seed_hash = account.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = seed_hash
            built['navigation']['backhome_details']['seed_sha256'] = seed_hash
            built['progression']['seed_sha256'] = seed_hash
            return built
        fresh_patch = patch.object(account, '_build_fresh_save', side_effect=fixture)
        fresh_patch.start(); self.addCleanup(fresh_patch.stop)
        path, _, inputs, config = ns['prepare'](True)
        plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
        try:
            game, _ = ns['auth'].authenticate(plan, session)
            init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
            body = plan._codec.encode('p45_pb.cs_45110', {'group_id':5009, 'heroes_cfg':[1084,0,0]})
            saved = game.handle(ClientFrame(45110, 1, 0, body, 8)); game.responses_sent(saved)
            self.assertEqual(plan._codec.decode('p45_pb.sc_45111', saved[-1].body)['result'], 0)
            revision = plan._settings_store.backend.revision
            invalid = plan._codec.encode('p45_pb.cs_45110', {'group_id':5009, 'heroes_cfg':[9999,0,0]})
            rejected = game.handle(ClientFrame(45110, 2, saved[-1].server_index, invalid, 8)); game.responses_sent(rejected)
            self.assertEqual([frame.command for frame in rejected], [45001,45111])
            self.assertEqual(plan._codec.decode('p45_pb.sc_45111', rejected[-1].body)['result'], 2)
            self.assertEqual(plan._settings_store.backend.revision, revision)
            self.assertEqual(plan._codec.decode('p45_pb.sc_45001', rejected[0].body)['boss_challenge_list'][0]['last_heroes_cfg'], [1084,0,0])
            game.close(); plan._settings_store.close()
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            game, _ = ns['auth'].authenticate(plan, session)
            init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
            normal = plan._codec.decode('p45_pb.sc_45001', next(frame.body for frame in init if frame.command == 45001))
            self.assertEqual(normal['boss_challenge_list'][0]['last_heroes_cfg'], [1084,0,0])
            from v5_server.business.h09_confirmed_effects import verify_reconstruction
            self.assertGreater(verify_reconstruction(plan._settings_store.backend)['commits'], 0)
        finally:
            plan._settings_store.close()

    def test_fixed_roster_switch_rollover_and_cold_replay(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'dream_101_fixture'}; exec(compile(source, 'dream_101_fixture', 'exec'), ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        old_now = ns['auth'].NOW; self.addCleanup(setattr, ns['auth'], 'NOW', old_now)
        now = [ns['NOW']]; ns['auth'].NOW = now[0]
        original = account._build_fresh_save
        def fixture(*args, **kwargs):
            built = original(*args, **kwargs)
            menu = {'mode': 0, 'next_refresh_time': weekly.period_bounds('dream', ns['NOW'])[1],
                    'difficulty_list': list(weekly.DIFFICULTY_LIST)}
            built['seed']['records'].insert(-1, {'command': 45201, 'message': 'p45_pb.sc_45201', 'values': menu})
            built['plan']['items'].insert(-1, {'command': 45201, 'message': 'p45_pb.sc_45201', 'provider': 'snapshot'})
            seed_hash = account.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = seed_hash
            built['navigation']['backhome_details']['seed_sha256'] = seed_hash
            built['progression']['seed_sha256'] = seed_hash
            return built
        fresh_patch = patch.object(account, '_build_fresh_save', side_effect=fixture)
        fresh_patch.start(); self.addCleanup(fresh_patch.stop)
        path, _, inputs, config = ns['prepare'](True)
        plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3'); plan._clock = lambda: now[0]
        try:
            game, _ = ns['auth'].authenticate(plan, session)
            init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
            def select(index, ident):
                body = plan._codec.encode('p45_pb.cs_45202', {'select': ident})
                frames = game.handle(ClientFrame(45202, index, game._highest_server_index, body, 8)); game.responses_sent(frames)
                self.assertEqual(plan._codec.decode('p45_pb.sc_45203', frames[-1].body)['result'], 0)
                return frames
            first = select(1, 101)
            roster = [r['id'] for r in plan._codec.decode('p45_pb.sc_45101', next(f.body for f in first if f.command == 45101))['boss_list']]
            self.assertEqual(len(set(roster)), 3)
            team_body = plan._codec.encode('p45_pb.cs_45108', {'id': roster[0], 'heroes_cfg':[1084, 0, 0]})
            team = game.handle(ClientFrame(45108, 2, game._highest_server_index, team_body, 8)); game.responses_sent(team)
            self.assertEqual(plan._codec.decode('p45_pb.sc_45109', team[-1].body)['result'], 0)
            p = plan._sqlite_runtime.role_state['gear_projectors'][45101]
            self.assertEqual(p._provider['boss_list'][0]['last_heroes_cfg'], [1084, 0, 0])
            select(3, 102)
            with patch('random.Random', side_effect=AssertionError('same-period switch sampled')):
                again = select(4, 101)
            self.assertEqual([r['id'] for r in plan._codec.decode('p45_pb.sc_45101', next(f.body for f in again if f.command == 45101))['boss_list']], roster)
            p = plan._sqlite_runtime.role_state['gear_projectors'][45101]
            self.assertEqual(p._provider['boss_list'][0]['last_heroes_cfg'], [1084, 0, 0])
            game.close(); now[0] = weekly.period_bounds('dream', now[0])[1]; ns['auth'].NOW = now[0]
            game, _ = ns['auth'].authenticate(plan, session)
            before = plan._settings_store.backend.revision; encode = plan._codec.encode
            def reject(message, value):
                if message == 'p45_pb.sc_45101': raise CodecError('injected')
                return encode(message, value)
            with patch.object(plan._codec, 'encode', side_effect=reject), self.assertRaises(InitializationError):
                game.handle(ClientFrame(10200, 0, 0, b'', 8))
            self.assertEqual(plan._settings_store.backend.revision, before)
            game.close(); game, _ = ns['auth'].authenticate(plan, session)
            frames = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(frames)
            facts = list(plan._settings_store.backend.read_history(plan._settings_store.backend.heads['settings'], 0,
                                                                     plan._settings_store.backend.heads['settings'].count))
            row = next(row for row in facts if row.get('kind') == 'weekly_period_v2')
            self.assertEqual(len(set(row['roster_101'])), 3)
            new_roster = row['roster_101']; game.close(); plan._settings_store.close()
            with patch('random.Random', side_effect=AssertionError('cold reconstruction sampled')):
                plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3'); plan._clock = lambda: now[0]
                game, _ = ns['auth'].authenticate(plan, session)
                init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                p = plan._sqlite_runtime.role_state['gear_projectors'][45101]
                self.assertEqual([r['id'] for r in p._provider['boss_list']], new_roster)
                from v5_server.business.h09_confirmed_effects import verify_reconstruction
                self.assertGreater(verify_reconstruction(plan._settings_store.backend)['commits'], 0)
        finally:
            plan._settings_store.close()
