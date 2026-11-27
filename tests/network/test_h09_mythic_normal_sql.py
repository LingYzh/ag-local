"""Synthetic normal mythic codec, authenticated battle and SQL claims."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from v5_server.business import h07_account_snapshot as account
from v5_server.network.framing import ClientFrame, FramingError
from v5_server.network.codec import CodecError
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError


class MythicNormalSqlTests(TestCase):
    def _isolated_sql_game(self, providers):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__':'normal_legacy_fixture'}
        exec(compile(source, 'normal_legacy_fixture', 'exec'), ns)
        temp = TemporaryDirectory(prefix='mythic-normal-legacy-sql-')
        self.addCleanup(temp.cleanup)
        ns['OUT'] = Path(temp.name)
        old_now = ns['auth'].NOW
        self.addCleanup(setattr, ns['auth'], 'NOW', old_now)
        ns['auth'].NOW = ns['NOW']
        original = account._build_fresh_save

        def fixture(*args, **kwargs):
            built = original(*args, **kwargs)
            for command, value in providers.items():
                built['seed']['records'].insert(-1, {
                    'command': command, 'message': f'p44_pb.sc_{command}', 'values': value,
                })
                built['plan']['items'].insert(-1, {
                    'command': command, 'message': f'p44_pb.sc_{command}', 'provider': 'snapshot',
                })
            seed = account.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = seed
            built['navigation']['backhome_details']['seed_sha256'] = seed
            built['progression']['seed_sha256'] = seed
            return built

        fresh_patch = patch.object(account, '_build_fresh_save', side_effect=fixture)
        fresh_patch.start()
        self.addCleanup(fresh_patch.stop)
        path, _, inputs, config = ns['prepare'](True)
        plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
        self.addCleanup(plan._settings_store.close)
        from v5_server.business.h08_battle_session import BattleSessions
        plan._battle_sessions = BattleSessions(lambda _owner: True, id_factory=lambda: 12345)
        plan._battle_udp_port = 32100
        game, _ = ns['auth'].authenticate(plan, session)
        self.addCleanup(game.close)
        init = game.handle(ClientFrame(10200, 0, 0, b'', 8))
        game.responses_sent(init)
        return ns, plan, game

    def _send(self, game, command, values):
        body = game._plan._codec.encode(f'p{command // 1000}_pb.cs_{command}', values)
        frame = ClientFrame(command, game._last_request_index + 1,
                            game._highest_server_index, body, 8)
        response = game.handle(frame)
        game.responses_sent(response)
        return response

    def _enter_normal(self, game, stage):
        common = {
            'type': 11, 'dest': stage, 'index': 0, 'activity_id': 0,
            'battle_times': 1, 'battle_vs': 305, 'opts': [],
            'cooperate_unique_skill_id': 0, 'cooperate_unique_skill_level': 0,
            'hero_list': [{'hero_id': 1084, 'hero_type': 1}],
            'mimir_info': [{'mimir_id': 0, 'hero_id': 0, 'chip_list': [], 'hero_chip_list': []}],
        }
        return self._send(game, 54030, {'common_info': common, 'is_restarted_battle': 0})

    @staticmethod
    def _decode(game, frames, command):
        frame = next(row for row in frames if row.command == command)
        return game._plan._codec.decode(f'p{command // 1000}_pb.sc_{command}', frame.body)

    def test_unknown_legacy_difficulty_does_not_break_period_projection(self):
        from v5_server.business import h08_weekly_mode_rules as weekly
        values = {44019: {'difficulty': 99, 'open_difficulty_list': [99],
                          'is_new_difficulty': False},
                  44009: {'clear_partition_id_list': [], 'main_partition_star_list': [],
                          'star_reward_provide_list': []}}
        projector = weekly.Projector(values)
        projector.advance_periods(1800000000, values)
        self.assertIsNone(projector._normal_state)
        with self.assertRaisesRegex(ValueError, 'normal-difficulty-invalid'):
            weekly.normal_seed(values)

    def test_r705_unselected_44016_uses_sqlite_legacy_route_and_keeps_progress(self):
        from v5_server.business import h08_weekly_modes as weekly_modes
        from v5_server.business import h08_weekly_mode_rules as weekly
        choices = [1001, *range(13, 0, -1)]
        progress = {
            'clear_partition_id_list': [1, 101],
            'main_partition_star_list': [1, 2],
            'star_reward_provide_list': [1],
        }
        _ns, plan, game = self._isolated_sql_game({
            44019: {'difficulty': 0, 'open_difficulty_list': choices, 'is_new_difficulty': False},
            44009: progress,
            44023: {'now_difficulty': 1, 'difficulty_id_can_choose': [1, 2, 3],
                    'is_new_difficulty': False, 'receive_reward': [], 'clear_list': [],
                    'challenge_info': []},
        })
        seeded = {row['command']: row['values'] for row in plan._seed['records']}
        self.assertEqual(seeded[44019]['open_difficulty_list'], choices)
        self.assertIn(1, plan._settings_store._allowed_role_targets.get('mythic_difficulty', set()))
        selected = self._send(game, 44016, {'difficulty': 1})
        self.assertEqual([row.command for row in selected], [44019, 44017])
        selected_status = self._decode(game, selected, 44019)
        self.assertEqual(selected_status, {
            'difficulty': 1, 'open_difficulty_list': choices, 'is_new_difficulty': False,
        })
        self.assertEqual(self._decode(game, selected, 44017), {'result': 0})
        settings = plan._settings_store.snapshot()
        self.assertEqual(settings['role_transactions'][-1]['kind'], 'mythic_difficulty')
        self.assertEqual(settings['role_transactions'][-1]['request'], {'difficulty': 1})
        projected, _, _, _ = weekly_modes._state(plan, settings, plan._now())
        self.assertEqual(projected[44009], progress)
        self.assertEqual(projected[44019], selected_status)

        claim = self._send(game, 44012, {'star': 2})
        self.assertEqual(self._decode(game, claim, 44013)['item_list'], weekly.normal_rules.REWARDS[1])
        settings = plan._settings_store.snapshot()
        projected, _, _, _ = weekly_modes._state(plan, settings, plan._now())
        self.assertEqual(projected[44009], {
            'clear_partition_id_list': [1, 101],
            'main_partition_star_list': [1, 2],
            'star_reward_provide_list': [1, 2],
        })
        self.assertEqual(projected[44019], selected_status)

        legacy = self._send(game, 44016, {'difficulty': 1001})
        self.assertEqual([row.command for row in legacy], [44019, 44017])
        self.assertEqual(self._decode(game, legacy, 44019), {
            'difficulty': 1001, 'open_difficulty_list': choices, 'is_new_difficulty': False,
        })
        settings = plan._settings_store.snapshot()
        self.assertEqual(settings['role_transactions'][-1]['kind'], 'mythic_difficulty')
        projected, _, _, _ = weekly_modes._state(plan, settings, plan._now())
        self.assertEqual(projected[44009]['clear_partition_id_list'], [1, 101])
        self.assertEqual(projected[44009]['main_partition_star_list'], [1, 2])
        self.assertEqual(projected[44009]['star_reward_provide_list'], [1, 2])
        blocked_entry = self._enter_normal(game, 3026001)
        self.assertEqual([row.command for row in blocked_entry], [54031])
        self.assertEqual(self._decode(game, blocked_entry, 54031), {'result': 2})

        returned = self._send(game, 44016, {'difficulty': 1})
        self.assertEqual(returned[-1].command, 44017)
        self.assertEqual(self._decode(game, returned, 44017), {'result': 0})
        before_reject = deepcopy(plan._settings_store.snapshot())
        before_revision = plan._settings_store.backend.revision
        before_values, _, before_balances, _ = weekly_modes._state(
            plan, before_reject, plan._now(),
        )
        rejected = self._send(game, 44016, {'difficulty': 99999})
        self.assertEqual([row.command for row in rejected], [44017])
        self.assertEqual(self._decode(game, rejected, 44017), {'result': 2})
        self.assertEqual(plan._settings_store.snapshot(), before_reject)
        self.assertEqual(plan._settings_store.backend.revision, before_revision)
        after_values, _, after_balances, _ = weekly_modes._state(
            plan, plan._settings_store.snapshot(), plan._now(),
        )
        self.assertEqual(after_values[44019], before_values[44019])
        self.assertEqual(after_values[44009], before_values[44009])
        self.assertEqual(after_balances, before_balances)
        entered = self._enter_normal(game, 3026001)
        self.assertEqual([row.command for row in entered], [54031, 54003, 54007])
        self.assertEqual(self._decode(game, entered, 54007)['battle_start']['result'], 0)

    def test_config_external_44016_choice_remains_selectable_in_sqlite(self):
        from v5_server.business import h08_weekly_modes as weekly_modes
        choices = [1002, 1001, *range(13, 0, -1)]
        progress = {
            'clear_partition_id_list': [2, 202],
            'main_partition_star_list': [1],
            'star_reward_provide_list': [1],
        }
        _ns, plan, game = self._isolated_sql_game({
            44019: {'difficulty': 1, 'open_difficulty_list': choices, 'is_new_difficulty': False},
            44009: progress,
            44023: {'now_difficulty': 1, 'difficulty_id_can_choose': [1, 2, 3],
                    'is_new_difficulty': False, 'receive_reward': [], 'clear_list': [],
                    'challenge_info': []},
        })
        seeded = {row['command']: row['values'] for row in plan._seed['records']}
        self.assertEqual(seeded[44019]['open_difficulty_list'], choices)
        self.assertIn(1002, plan._settings_store._allowed_role_targets.get('mythic_difficulty', set()))
        selected = self._send(game, 44016, {'difficulty': 1002})
        self.assertEqual([row.command for row in selected], [44019, 44017])
        self.assertEqual(self._decode(game, selected, 44019), {
            'difficulty': 1002, 'open_difficulty_list': choices, 'is_new_difficulty': False,
        })
        settings = plan._settings_store.snapshot()
        self.assertEqual(settings['role_transactions'][-1]['kind'], 'mythic_difficulty')
        projected, _, _, _ = weekly_modes._state(plan, settings, plan._now())
        self.assertEqual(projected[44009], progress)
        blocked_entry = self._enter_normal(game, 3026001)
        self.assertEqual([row.command for row in blocked_entry], [54031])
        self.assertEqual(self._decode(game, blocked_entry, 54031), {'result': 2})

        selected = self._send(game, 44016, {'difficulty': 2})
        self.assertEqual([row.command for row in selected], [44019, 44017])
        self.assertEqual(self._decode(game, selected, 44019), {
            'difficulty': 2, 'open_difficulty_list': choices, 'is_new_difficulty': False,
        })
        entered = self._enter_normal(game, 3026002)
        self.assertEqual([row.command for row in entered], [54031, 54003, 54007])
        self.assertEqual(self._decode(game, entered, 54007)['battle_start']['result'], 0)

    def test_verified_battle_stars_claim_and_cold_reconstruction(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__':'normal_fixture'}; exec(compile(source, 'normal_fixture', 'exec'), ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        old = ns['auth'].NOW; self.addCleanup(setattr, ns['auth'], 'NOW', old); ns['auth'].NOW = ns['NOW']
        original = account._build_fresh_save
        def fixture(*args, **kwargs):
            built = original(*args, **kwargs)
            for command, value in ((44019, {'difficulty':1,'open_difficulty_list':[1,2], 'is_new_difficulty':True}),
                    (44009, {'clear_partition_id_list':[], 'main_partition_star_list':[], 'star_reward_provide_list':[]})):
                built['seed']['records'].insert(-1, {'command':command,'message':f'p44_pb.sc_{command}','values':value})
                built['plan']['items'].insert(-1, {'command':command,'message':f'p44_pb.sc_{command}','provider':'snapshot'})
            seed = account.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = seed; built['navigation']['backhome_details']['seed_sha256'] = seed
            built['progression']['seed_sha256'] = seed
            return built
        fresh_patch = patch.object(account, '_build_fresh_save', side_effect=fixture)
        fresh_patch.start(); self.addCleanup(fresh_patch.stop)
        path, _, inputs, config = ns['prepare'](True)
        plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
        try:
            from v5_server.business.h08_battle_session import BattleSessions
            from v5_server.business import h08_battle_player
            from v5_server.network.battle_report import PrologueReport
            plan._battle_sessions = BattleSessions(lambda _owner:True, id_factory=lambda:12345)
            plan._battle_udp_port = 32100
            game, _ = ns['auth'].authenticate(plan, session)
            init = game.handle(ClientFrame(10200,0,0,b'',8)); game.responses_sent(init)
            common = {'type':11,'dest':3026001,'index':0,'activity_id':0,'battle_times':1,
                      'battle_vs':305,'opts':[],'cooperate_unique_skill_id':0,'cooperate_unique_skill_level':0,
                      'hero_list':[{'hero_id':1084,'hero_type':1}],
                      'mimir_info':[{'mimir_id':0,'hero_id':0,'chip_list':[],'hero_chip_list':[]}]}
            body = plan._codec.encode('p54_pb.cs_54030', {'common_info':common,'is_restarted_battle':0})
            player = account._fresh_minimum(plan._codec, 'p54_pb.sc_54003')
            before_entry = plan._settings_store.backend.revision
            original_encode = plan._codec.encode
            def fail_entry(name, value):
                if name == 'p54_pb.sc_54007': raise CodecError('injected-entry')
                return original_encode(name, value)
            with patch.object(h08_battle_player, 'build_player', return_value=player):
                with patch.object(plan._codec, 'encode', side_effect=fail_entry):
                    failed = game.handle(ClientFrame(54030,1,0,body,8)); game.responses_sent(failed)
                self.assertEqual(plan._codec.decode('p54_pb.sc_54031',failed[-1].body)['result'],2)
                self.assertEqual(plan._settings_store.backend.revision,before_entry)
                self.assertIsNone(plan._battle_sessions.current())
                enter = game.handle(ClientFrame(54030,2,failed[-1].server_index,body,8)); game.responses_sent(enter)
            self.assertEqual([frame.command for frame in enter], [54031,54003,54007])
            battle = plan._battle_sessions.current(); self.assertIsNotNone(battle)
            peer = ('fixture',1); plan._battle_sessions.ready(peer,battle.player_id,battle.battle_id)
            plan._battle_sessions.accept_report(peer,PrologueReport(battle.battle_id,battle.player_id,1,181000,(60001,),(1,),0))
            body = plan._codec.encode('p54_pb.cs_54032', {'battle_id':battle.battle_id})
            settled = game.handle(ClientFrame(54032,3,enter[-1].server_index,body,8)); game.responses_sent(settled)
            self.assertEqual([frame.command for frame in settled], [44009,54033])
            progress = plan._codec.decode('p44_pb.sc_44009',settled[0].body)
            self.assertEqual(progress['main_partition_star_list'], [1,2])
            claim = plan._codec.encode('p44_pb.cs_44012', {'star':2})
            before = plan._settings_store.backend.revision
            encode, original_frame = plan._codec.encode, account.encode_server_frame
            def fail_body(name, value):
                if name == 'p44_pb.sc_44013': raise CodecError('injected')
                return encode(name, value)
            def fail_frame(frame):
                if frame.command == 44013: raise FramingError('injected')
                return original_frame(frame)
            ack = settled[-1].server_index
            for failure in (patch.object(plan._codec,'encode',side_effect=fail_body),
                            patch.object(account,'encode_server_frame',side_effect=fail_frame),
                            patch.object(plan._settings_store.backend,'commit',side_effect=StoreError('injected'))):
                with failure:
                    try:
                        failed = game.handle(ClientFrame(44012,4,ack,claim,8))
                    except (InitializationError, CodecError, FramingError):
                        pass
                    else:
                        self.assertEqual(plan._codec.decode('p44_pb.sc_44013',failed[-1].body)['result'],2)
                self.assertEqual(plan._settings_store.backend.revision,before)
                game.close(); game, _ = ns['auth'].authenticate(plan,session)
                init = game.handle(ClientFrame(10200,0,0,b'',8)); game.responses_sent(init); ack = init[-1].server_index
            rewarded = game.handle(ClientFrame(44012,4,ack,claim,8)); game.responses_sent(rewarded)
            self.assertEqual(plan._codec.decode('p44_pb.sc_44013',rewarded[-1].body)['result'],0)
            revision = plan._settings_store.backend.revision
            duplicate = game.handle(ClientFrame(44012,5,rewarded[-1].server_index,claim,8)); game.responses_sent(duplicate)
            self.assertEqual(plan._codec.decode('p44_pb.sc_44013',duplicate[-1].body)['result'],2)
            self.assertEqual(plan._settings_store.backend.revision,revision)
            from v5_server.business.h09_confirmed_effects import verify_reconstruction
            self.assertGreater(verify_reconstruction(plan._settings_store.backend)['commits'],0)
            game.close(); plan._settings_store.close()
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            game, _ = ns['auth'].authenticate(plan, session)
            init = game.handle(ClientFrame(10200,0,0,b'',8)); game.responses_sent(init)
            progress = plan._codec.decode('p44_pb.sc_44009',next(f.body for f in init if f.command==44009))
            self.assertEqual(progress['main_partition_star_list'],[1,2])
            self.assertEqual(progress['star_reward_provide_list'],[2])
            from v5_server.business import h08_weekly_mode_rules as weekly
            from v5_server.business.h09_sqlite_store import canonical
            old_period = weekly.period_bounds('mythic',ns['NOW'])[0]
            key = canonical(['weekly_normal_claim',2,old_period]).decode('ascii')
            self.assertIsNotNone(plan._settings_store.backend.receipt(key))
            later = weekly.period_bounds('mythic',ns['NOW'])[1]
            game.close(); plan._clock = lambda: later
            game, _ = ns['auth'].authenticate(plan, session)
            before = plan._settings_store.backend.revision; encode = plan._codec.encode
            def fail_period(name,value):
                if name == 'p44_pb.sc_44009': raise CodecError('injected-period')
                return encode(name,value)
            with patch.object(plan._codec,'encode',side_effect=fail_period), self.assertRaises(InitializationError):
                game.handle(ClientFrame(10200,0,0,b'',8))
            self.assertEqual(plan._settings_store.backend.revision,before)
            game.close(); game, _ = ns['auth'].authenticate(plan, session)
            init = game.handle(ClientFrame(10200,0,0,b'',8)); game.responses_sent(init)
            new = plan._codec.decode('p44_pb.sc_44009',next(f.body for f in init if f.command==44009))
            for field in ('clear_partition_id_list','main_partition_star_list','star_reward_provide_list'):
                self.assertEqual(new.get(field, []), [])
            self.assertIsNotNone(plan._settings_store.backend.receipt(key))
            self.assertGreater(verify_reconstruction(plan._settings_store.backend)['commits'],0)
        finally:
            plan._settings_store.close()
