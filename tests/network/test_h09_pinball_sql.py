"""Actual authentication/Codec/CAS on a disposable SQL save; synthetic scores."""
from copy import deepcopy
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h09_pinball_projector as mode
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.business.h09_confirmed_effects import verify_reconstruction
from v5_server.business.h08_battle_session import BattleSessions
from v5_server.network.battle_report import ModeReport
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame, FramingError


class PinballSqlTests(TestCase):
    def setUp(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'pinball_sql_fixture'}
        exec(compile(source, 'pinball_sql_fixture', 'exec'), ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        self.auth = ns['auth']; self.addCleanup(setattr, self.auth, 'NOW', self.auth.NOW)
        self.auth.NOW = ns['NOW']
        self.path, _, self.inputs, self.config = ns['prepare'](True)
        self.plan, self.session = self.auth.make_plan(self.inputs, self.config, self.path / 'save.sqlite3')
        self.addCleanup(lambda: self.plan.close())
        self.ids = count(2**40)
        self.open()

    def open(self):
        self.plan._clock = lambda: self.auth.NOW
        self.game, self.broker = self.auth.authenticate(self.plan, self.session)
        self.index = 0
        self.plan._battle_sessions = BattleSessions(lambda owner: owner is self.game,
            id_factory=lambda: next(self.ids))
        self.plan._battle_udp_port = 32100
        frames = self.handle(ClientFrame(10200, 0, 0, b'', 8))
        self.game.responses_sent(frames)
        commands = [frame.command for frame in frames]
        self.assertEqual(commands.count(89401), 1)
        self.assertLess(commands.index(89401), commands.index(10201))
        activity = next(self.plan._codec.decode('p11_pb.sc_11001', frame.body)
                        for frame in frames if frame.command == 11001)
        rows = {row['activity_id']: row for row in activity['activity_list']}
        self.assertEqual(rows[3840801]['template'], 408)
        self.assertEqual(rows[3840801]['sub_activity_id_list'], [3840901, 3800401])
        self.assertEqual(rows[3800401]['sub_activity_id_list'], [3800410, 3800411, 3800412])
        self.assertEqual(rows[3840801]['stop_time'], 0xffffffff)

    def handle(self, frame):
        with self.auth.forbid_scan()[0], self.auth.forbid_scan()[1]:
            return self.game.handle(frame)

    def call(self, command, request):
        package = command // 1000
        self.index += 1
        body = self.plan._codec.encode(f'p{package}_pb.cs_{command}', request)
        frame = ClientFrame(command, self.index, self.game._highest_server_index, body, 8)
        frames = self.handle(frame)
        self.game.responses_sent(frames)
        response = next(frame for frame in frames if frame.command == command + 1)
        return self.plan._codec.decode(f'p{package}_pb.sc_{command+1}', response.body), frames, frame

    def current(self):
        return self.plan._sqlite_runtime.role_state['gear_projectors'][mode.REPLAY_KEY]

    def cold(self):
        self.game.close(); self.plan.close()
        with self.auth.forbid_scan()[0], self.auth.forbid_scan()[1]:
            self.plan, self.session = self.auth.make_plan(self.inputs, self.config, self.path / 'save.sqlite3')
            self.open()

    def reconnect(self):
        self.game.close(); self.open()

    def unlock_boss(self):
        for stage in range(40601, 40605):
            self.assertEqual(self.call(89402, {'stage_id': stage, 'score': 0, 'harm': 10000})[0]['result'], 0)

    def enter_boss(self):
        reply, frames, _ = self.call(54030, {'common_info': {
            'type': 603, 'dest': 5300105, 'activity_id': 3840801,
            'battle_times': 1, 'index': 0, 'battle_vs': 305,
            'cooperate_unique_skill_id': 0, 'cooperate_unique_skill_level': 1,
            'hero_list': [{'hero_id': 235, 'hero_type': 2, 'owner_id': 0}],
            'mimir_info': [{'mimir_id': 0, 'hero_id': 0}]}, 'is_restarted_battle': 0})
        self.assertEqual(reply['result'], 0)
        player = next(self.plan._codec.decode('p54_pb.sc_54003', frame.body)
                      for frame in frames if frame.command == 54003)
        heroes = player['player_info']['player_battle_info']['hero_list']
        self.assertEqual(len(heroes), 1)
        self.assertEqual(heroes[0]['hero_base_info']['id'], 235)
        self.assertEqual(len(heroes[0]['equip_list']), 6)
        return self.plan._battle_sessions.current()

    def boss_report(self, outcome=1):
        battle = self.plan._battle_sessions.current()
        peer = ('pinball-synthetic', 1)
        self.plan._battle_sessions.ready(peer, battle.player_id, battle.battle_id)
        self.plan._battle_sessions.accept_report(peer, ModeReport(battle.battle_id,
            battle.player_id, outcome, 120000, (60001,), (1,)))
        return battle

    def test_boss_lease_full_route_challenge_and_cold_identity(self):
        self.unlock_boss()
        own = deepcopy(self.plan._sqlite_runtime.role_state['own'])
        before = self.auth.summary(self.plan)
        battle = self.enter_boss()
        self.assertEqual(battle.wire_dest, 5300105)
        self.assertEqual(self.auth.summary(self.plan), before)  # no entry cost or role event
        state = self.current().private_state_dto()
        self.cold()
        before = self.auth.summary(self.plan)
        self.assertEqual(self.call(54032, {'battle_id': battle.battle_id})[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertEqual(self.current().private_state_dto(), state)
        battle = self.enter_boss()
        self.boss_report(3)
        before = self.auth.summary(self.plan)
        reply, _, _ = self.call(54032, {'battle_id': battle.battle_id})
        self.assertEqual(reply['result'], 0)
        self.assertEqual(reply['battle_result']['result'], 3)
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertEqual(self.current().private_state_dto(), state)
        battle = self.enter_boss()
        self.boss_report()
        self.auth.NOW += 5
        reply, frames, _ = self.call(54032, {'battle_id': battle.battle_id})
        self.assertEqual(reply['result'], 0)
        self.assertTrue({89401, 28007, 54033} <= {frame.command for frame in frames})
        self.assertEqual(self.current()._state['story_harm'], 40000)
        self.assertIn(40605, self.current()._state['cleared_stage_list'])
        self.assertEqual(self.plan._sqlite_runtime.role_state['own'], own)
        before = self.auth.summary(self.plan)
        reply, frames, _ = self.call(54032, {'battle_id': battle.battle_id})
        self.assertEqual(reply['result'], 0)
        self.assertEqual([frame.command for frame in frames], [54033])
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertEqual(self.call(89404, {'activity_id': 3840801, 'skill_list': [40603]})[0]['result'], 0)
        before = self.auth.summary(self.plan)
        self.assertEqual(self.call(54032, {'battle_id': battle.battle_id})[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), before)
        for stage in range(40606, 40613):
            self.assertEqual(self.call(89402, {'stage_id': stage, 'score': 0, 'harm': 10000})[0]['result'], 0)
        for score in (60000, 40000):
            self.assertEqual(self.call(89402, {'stage_id': 40650, 'score': score, 'harm': 0})[0]['result'], 0)
        state = self.current().private_state_dto()
        self.assertEqual(state['cleared_stage_list'], list(range(40601, 40613)))
        self.assertEqual(state['story_harm'], 110000)
        self.assertEqual(state['challenge_score'], 60000)
        self.assertEqual(state['challenge_points'], 100000)
        from v5_server.business.h09_pinball_task_rules import TASKS
        rows = self.plan._sqlite_runtime.task_state['projector'].tasks
        for ident, config in TASKS.items():
            self.assertEqual(rows[ident]['progress'], config['need'], ident)
            self.assertEqual(rows[ident]['complete_flag'], 0)
        self.cold()
        self.assertEqual(self.current().private_state_dto(), state)
        self.assertEqual(self.plan._sqlite_runtime.role_state['own'], own)
        self.assertGreater(verify_reconstruction(self.plan._settings_store.backend)['commits'], 0)

    def test_boss_required_entry_and_win_frames_and_sql_are_atomic(self):
        from v5_server.business import h07_account_snapshot as account
        self.unlock_boss()
        encode, encode_frame = self.plan._codec.encode, account.encode_server_frame
        def bad_entry_body(message, payload):
            if message == 'p54_pb.sc_54003':
                raise CodecError('injected-pinball-player-body')
            return encode(message, payload)
        def bad_entry_frame(value):
            if value.command == 54007:
                raise FramingError('injected-pinball-start-frame')
            return encode_frame(value)
        for failure in (patch.object(self.plan._codec, 'encode', side_effect=bad_entry_body),
                        patch.object(account, 'encode_server_frame', side_effect=bad_entry_frame)):
            before = self.auth.summary(self.plan)
            with failure, self.assertRaises((InitializationError, CodecError, FramingError)):
                self.enter_boss()
            self.assertEqual(self.auth.summary(self.plan), before)
            self.assertIsNone(self.plan._battle_sessions.current())
            self.reconnect()
        def bad_win_body(message, payload):
            if message == 'p89_pb.sc_89401':
                raise CodecError('injected-pinball-boss-provider')
            return encode(message, payload)
        def bad_win_frame(value):
            if value.command == 54033:
                raise FramingError('injected-pinball-boss-result')
            return encode_frame(value)
        for failure in (patch.object(self.plan._codec, 'encode', side_effect=bad_win_body),
                patch.object(account, 'encode_server_frame', side_effect=bad_win_frame),
                patch.object(self.plan._settings_store.backend, 'commit', side_effect=StoreError('injected-pinball-boss-sql'))):
            battle = self.enter_boss()
            self.boss_report()
            before, mode_before = self.auth.summary(self.plan), self.current().private_state_dto()
            sequence = (self.game._last_request_index, self.game._last_ack,
                        self.game._highest_server_index, self.game._next_server_index)
            with failure, self.assertRaises((InitializationError, CodecError, FramingError, StoreError)):
                self.call(54032, {'battle_id': battle.battle_id})
            self.assertEqual(self.auth.summary(self.plan), before)
            self.assertEqual(self.current().private_state_dto(), mode_before)
            self.assertEqual((self.game._last_request_index, self.game._last_ack,
                             self.game._highest_server_index, self.game._next_server_index), sequence)
            self.reconnect()
        battle = self.enter_boss()
        self.boss_report()
        self.assertEqual(self.call(54032, {'battle_id': battle.battle_id})[0]['result'], 0)
        self.assertIn(40605, self.current()._state['cleared_stage_list'])
        self.assertEqual(self.current()._state['performance_sequence'], 5)

    def test_accumulation_equip_cold_confirmed_and_transport_identity(self):
        for position, report in enumerate(({'stage_id': 40601, 'score': 9, 'harm': 90},) * 2):
            reply, frames, request = self.call(89402, report)
            self.assertEqual(reply['result'], 0)
            if position == 0:
                self.assertLess([frame.command for frame in frames].index(89401),
                                [frame.command for frame in frames].index(89403))
            else:
                # Cumulative server-only harm changes without changing 89401.
                self.assertNotIn(89401, [frame.command for frame in frames])
        state = self.current().private_state_dto()
        self.assertEqual(state['performance_sequence'], 2)
        self.assertEqual(state['story_harm'], 180)
        self.assertEqual(state['cleared_stage_list'], [40601])
        self.assertEqual(self.call(89404, {'activity_id': 3840801, 'skill_list': [40603]})[0]['result'], 0)
        self.assertEqual(self.current()._state['performance_sequence'], 2)
        before = self.auth.summary(self.plan)
        for command, body in ((89402, {'stage_id': 40605, 'score': 0, 'harm': 0}),
                (89402, {'stage_id': 40650, 'score': 9, 'harm': 90}),
                (89404, {'activity_id': 3840801, 'skill_list': [40603, 40603]})):
            self.assertEqual(self.call(command, body)[0]['result'], 2)
            self.assertEqual(self.auth.summary(self.plan), before)
        state = self.current().private_state_dto()
        self.cold()
        self.assertEqual(self.current().private_state_dto(), state)
        self.assertGreater(verify_reconstruction(self.plan._settings_store.backend)['commits'], 0)
        # The fixed client provides no cross-connection play nonce. A new
        # accepted report accumulates; an already consumed request idx rejects.
        self.assertEqual(self.call(89402, {'stage_id': 40601, 'score': 9, 'harm': 90})[0]['result'], 0)
        self.assertEqual(self.current()._state['story_harm'], 270)
        before = self.auth.summary(self.plan)
        with self.assertRaises(InitializationError):
            self.handle(ClientFrame(89402, self.index, self.game._highest_server_index,
                self.plan._codec.encode('p89_pb.cs_89402', {'stage_id': 40601, 'score': 9, 'harm': 90}), 8))
        self.assertEqual(self.auth.summary(self.plan), before)

    def test_required_provider_ack_and_sql_failure_leave_no_report(self):
        from v5_server.business import h07_account_snapshot as account
        encode, frame = self.plan._codec.encode, account.encode_server_frame
        def fail_body(message, payload):
            if message == 'p89_pb.sc_89401':
                raise CodecError('injected-pinball-body')
            return encode(message, payload)
        def fail_frame(value):
            if value.command == 89403:
                raise FramingError('injected-pinball-ack')
            return frame(value)
        for failure in (patch.object(self.plan._codec, 'encode', side_effect=fail_body),
                patch.object(account, 'encode_server_frame', side_effect=fail_frame),
                patch.object(self.plan._settings_store.backend, 'commit', side_effect=StoreError('injected-pinball-sql'))):
            before = self.auth.summary(self.plan)
            old = deepcopy(self.plan._sqlite_runtime.role_state)
            sequence = (self.game._last_request_index, self.game._last_ack,
                        self.game._highest_server_index, self.game._next_server_index)
            with failure, self.assertRaises((InitializationError, CodecError, FramingError, StoreError)):
                self.call(89402, {'stage_id': 40601, 'score': 10, 'harm': 100})
            self.assertEqual(self.auth.summary(self.plan), before)
            self.assertEqual(set(self.plan._sqlite_runtime.role_state['gear_projectors']), set(old['gear_projectors']))
            self.assertEqual((self.game._last_request_index, self.game._last_ack,
                             self.game._highest_server_index, self.game._next_server_index), sequence)
            self.reconnect()
        self.assertEqual(self.call(89402, {'stage_id': 40601, 'score': 10, 'harm': 100})[0]['result'], 0)
        self.assertEqual(self.current()._state['performance_sequence'], 1)
        self.assertGreater(verify_reconstruction(self.plan._settings_store.backend)['commits'], 0)

    def test_task_single_batch_failures_and_permanent_cold_dedupe(self):
        from v5_server.business import h07_account_snapshot as account
        tasks = self.plan._sqlite_runtime.task_state['projector'].tasks
        self.assertEqual(tasks[40604001]['progress'], 0)
        reply, frames, _ = self.call(89402, {'stage_id': 40601, 'score': 1, 'harm': 100000})
        self.assertEqual(reply['result'], 0)
        self.assertTrue({89401, 28007, 89403} <= {frame.command for frame in frames})
        self.assertLess([frame.command for frame in frames].index(28007),
                        [frame.command for frame in frames].index(89403))
        tasks = self.plan._sqlite_runtime.task_state['projector'].tasks
        self.assertEqual(tasks[40604001]['progress'], 1)
        self.assertEqual(tasks[40605016]['progress'], 100000)
        # The uncompleted last row must roll back the whole batch.
        before = self.auth.summary(self.plan)
        self.assertEqual(self.call(28014, {'type': 3002, 'id_list': [40604001, 40604002]})[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), before)
        encode, frame_encode = self.plan._codec.encode, account.encode_server_frame
        def body_failure(message, payload):
            if message == 'p17_pb.sc_17023':
                raise CodecError('injected-pinball-task-inventory')
            return encode(message, payload)
        def frame_failure(value):
            if value.command == 28011:
                raise FramingError('injected-pinball-task-ack')
            return frame_encode(value)
        for failure in (patch.object(self.plan._codec, 'encode', side_effect=body_failure),
                patch.object(account, 'encode_server_frame', side_effect=frame_failure),
                patch.object(self.plan._settings_store.backend, 'commit', side_effect=StoreError('injected-pinball-task-sql'))):
            before = self.auth.summary(self.plan)
            with failure, self.assertRaises((InitializationError, CodecError, FramingError, StoreError)):
                self.call(28010, {'id': 40604001})
            self.assertEqual(self.auth.summary(self.plan), before)
            self.reconnect()
        reply, frames, _ = self.call(28010, {'id': 40604001})
        self.assertEqual(reply['result'], 0)
        self.assertEqual(reply['reward_list'], [{'id': 1, 'num': 40}, {'id': 40104, 'num': 5}, {'id': 2, 'num': 30000}])
        self.assertIn(17023, [frame.command for frame in frames])
        self.assertEqual(self.call(28014, {'type': 3002, 'id_list': [40605001, 40605016]})[0]['result'], 0)
        for stage in (40602, 40603):
            self.assertEqual(self.call(89402, {'stage_id': stage, 'score': 0, 'harm': 0})[0]['result'], 0)
        self.assertEqual(self.call(28014, {'type': 211, 'id_list': [60525]})[0]['result'], 0)
        receipt_rows = self.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,result_payload FROM claim_receipts WHERE family='task_reward_permanent' ORDER BY receipt_key").fetchall()
        self.assertEqual(len(receipt_rows), 4)
        state = self.current().private_state_dto()
        self.cold()
        self.assertEqual(self.current().private_state_dto(), state)
        before = self.auth.summary(self.plan)
        reply, _, _ = self.call(28010, {'id': 40604001})
        self.assertEqual(reply['result'], 0)
        self.assertEqual(reply.get('reward_list', []), [])
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertEqual(self.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,result_payload FROM claim_receipts WHERE family='task_reward_permanent' ORDER BY receipt_key").fetchall(), receipt_rows)
        self.assertGreater(verify_reconstruction(self.plan._settings_store.backend)['commits'], 0)
