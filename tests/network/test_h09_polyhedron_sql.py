"""Private generated SQLite account and real transport; synthetic battle results."""
from copy import deepcopy
from itertools import count
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h09_polyhedron as engine
from v5_server.business import h09_polyhedron_projector as mode
from v5_server.business import h09_polyhedron_battle as battle
from v5_server.business.h08_battle_session import BattleSessions
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.network.battle_report import ModeReport
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame, FramingError


class PolyhedronSqlTests(TestCase):
    def setUp(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'polyhedron_sql_fixture'}
        exec(compile(source, 'polyhedron_sql_fixture', 'exec'), ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        self.auth = ns['auth']; self.addCleanup(setattr, self.auth, 'NOW', self.auth.NOW)
        self.auth.NOW = ns['NOW']
        self.path, _, self.inputs, self.config = ns['prepare'](True)
        self.plan, self.session = self.auth.make_plan(self.inputs, self.config, self.path / 'save.sqlite3')
        self.addCleanup(lambda: self.plan.close())
        self.ids = count(2**40)
        self.rng = random.Random(427)
        rng_patch = patch.object(engine.random, 'SystemRandom', return_value=self.rng)
        rng_patch.start(); self.addCleanup(rng_patch.stop)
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
        mode_frames = [frame for frame in frames if frame.command == 18001]
        self.assertEqual(len(mode_frames), 1)
        self.assertLess([frame.command for frame in frames].index(18001),
                        [frame.command for frame in frames].index(10201))

    def handle(self, frame):
        with self.auth.forbid_scan()[0], self.auth.forbid_scan()[1]:
            return self.game.handle(frame)

    def call(self, command, request):
        package = 54 if command in (54030, 54032) else command // 1000
        self.index += 1
        body = self.plan._codec.encode(f'p{package}_pb.cs_{command}', request)
        frames = self.handle(ClientFrame(command, self.index, self.game._highest_server_index, body, 8))
        self.game.responses_sent(frames)
        response = next(frame for frame in frames if frame.command == command + 1)
        return self.plan._codec.decode(f'p{package}_pb.sc_{command+1}', response.body), frames

    def current(self):
        return self.plan._sqlite_runtime.role_state['gear_projectors'][mode.REPLAY_KEY]

    def cold(self):
        self.game.close(); self.plan.close()
        with self.auth.forbid_scan()[0], self.auth.forbid_scan()[1], \
                patch.object(engine.random, 'SystemRandom', side_effect=AssertionError('cold mode RNG')):
            self.plan, self.session = self.auth.make_plan(self.inputs, self.config, self.path / 'save.sqlite3')
            self.open()

    def reconnect(self):
        self.game.close()
        self.open()

    def test_reward_failures_are_atomic_and_retryable(self):
        from v5_server.business import h07_account_snapshot as account
        self.start()
        original_encode, original_frame = self.plan._codec.encode, account.encode_server_frame
        def fail_body(message, payload):
            if message == 'p17_pb.sc_17023':
                raise CodecError('injected-required-inventory-body')
            return original_encode(message, payload)
        def fail_frame(frame):
            if frame.command == 18019:
                raise FramingError('injected-required-ack-frame')
            return original_frame(frame)
        for failure in (patch.object(self.plan._codec, 'encode', side_effect=fail_body),
                        patch.object(account, 'encode_server_frame', side_effect=fail_frame),
                        patch.object(self.plan._settings_store.backend, 'commit', side_effect=StoreError('injected-sql'))):
            before, state = self.auth.summary(self.plan), self.current().private_state_dto()
            sequence = (self.game._last_request_index, self.game._last_ack,
                        self.game._highest_server_index, self.game._next_server_index)
            with failure, self.assertRaises((InitializationError, CodecError, FramingError, StoreError)):
                self.call(18018, {})
            self.assertEqual(self.auth.summary(self.plan), before)
            self.assertEqual(self.current().private_state_dto(), state)
            self.assertEqual((self.game._last_request_index, self.game._last_ack,
                             self.game._highest_server_index, self.game._next_server_index), sequence)
            self.reconnect()
        self.assertEqual(self.call(18018, {})[0]['result'], 0)
        self.assertEqual(self.plan._settings_store.backend._conn.execute(
            "SELECT count(*) FROM claim_receipts WHERE family='polyhedron_run'").fetchone()[0], 1)

    def test_period_reset_is_atomic_and_cold_clock_rollback_is_readonly(self):
        self.start()
        self.assertEqual(self.call(18018, {})[0]['result'], 0)
        self.assertEqual(self.call(66000, {'type': 1})[0]['result'], 0)
        old = self.current().private_state_dto()
        self.assertGreater(old['exp45'], 0)
        self.auth.NOW = old['period_start'] + 7 * 86400
        from v5_server.business import h07_account_snapshot as account
        original = account.encode_server_frame
        def fail_frame(frame):
            if frame.command == 17023:
                raise FramingError('injected-period-inventory-frame')
            return original(frame)
        before = self.auth.summary(self.plan)
        with patch.object(account, 'encode_server_frame', side_effect=fail_frame), self.assertRaises(InitializationError):
            self.call(66000, {'type': 1})
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertEqual(self.current().private_state_dto(), old)
        # A framing failure closes the transient connection; login also owns
        # the due period candidate and must publish the same durable result.
        self.reconnect()
        self.assertEqual(self.current()._state['period_start'], self.auth.NOW)
        self.assertEqual(self.current()._state['exp45'], 0)
        self.auth.NOW += 7 * 86400
        # A rejected claim still commits the independently due period fact.
        response, frames = self.call(66000, {'type': 1})
        self.assertEqual(response['result'], 2)
        self.assertTrue({18001, 17023} <= {frame.command for frame in frames})
        new = self.current().private_state_dto()
        self.assertEqual(new['period_start'], self.auth.NOW)
        self.assertEqual(new['claims'], [])
        self.assertEqual(new['exp45'], 0)
        self.assertEqual(new['terminal_exp'], old['terminal_exp'])
        self.assertEqual(new['run'], old['run'])
        self.assertEqual(new['reset_times'], 1)
        self.cold()
        self.assertEqual(self.current().private_state_dto(), new)
        before = self.auth.summary(self.plan)
        self.auth.NOW = old['last_time']
        self.assertEqual(self.call(66000, {'type': 1})[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertEqual(self.current().private_state_dto(), new)

    def start(self):
        reply, frames = self.call(18010, {'hero_id_list': [1084], 'beacon_id_list': [], 'difficulty': 1})
        self.assertEqual(reply['result'], 0)
        self.assertIn(18001, [frame.command for frame in frames])

    def common(self):
        state = self.current()._state
        run = state['run']
        return {'type': 52, 'dest': run['stage']['stage_id'], 'activity_id': state['activity_id'],
            'battle_times': 1, 'index': 0, 'battle_vs': 305,
            'cooperate_unique_skill_id': run['combo'], 'cooperate_unique_skill_level': 1,
            'hero_list': [{'hero_id': mode.rules.HEROES[hero]['standard_id'], 'hero_type': 2, 'owner_id': 0}
                          for hero in engine.battle_heroes(run)],
            'mimir_info': [{'mimir_id': 0, 'hero_id': 0}]}

    def enter(self):
        reply, frames = self.call(54030, {'common_info': self.common(), 'is_restarted_battle': 0})
        self.assertEqual(reply['result'], 0)
        self.assertTrue({18001, 54031, 54003, 54007} <= {frame.command for frame in frames})
        return self.plan._battle_sessions.current()

    def test_selected_fight_team_is_owned_by_polyhedron_and_cold_restored_for_battle(self):
        self.start()
        reply, frames = self.call(18028, {'fight_id_list': [1084]})
        self.assertEqual(reply['result'], 0)
        self.assertIn(18001, [frame.command for frame in frames])
        selected = self.current().private_state_dto()
        self.assertEqual(selected['run']['fight'], [1084])
        self.assertEqual(engine.battle_heroes(selected['run']), [1084])

        self.cold()
        restored = self.current().private_state_dto()
        self.assertEqual(restored, selected)
        self.assertEqual(self.common()['hero_list'], [
            {'hero_id': mode.rules.HEROES[1084]['standard_id'],
             'hero_type': 2, 'owner_id': 0},
        ])
        session = self.enter()
        self.assertEqual(session.hero_ids, (1084,))
        self.assertEqual(self.current()._state['run']['latest']['heroes'], [1084])

    def test_undecodable_63006_push_is_diagnosed_without_closing_or_writing(self):
        before_settings = self.plan._settings_store.snapshot()
        before_bytes = Path(self.plan._settings_store._path).read_bytes()
        before_projectors = deepcopy(
            self.plan._sqlite_runtime.role_state['gear_projectors'],
        )
        before_sequence = (self.game._last_request_index, self.game._last_ack,
                           self.game._highest_server_index, self.game._next_server_index)

        replies = self.handle(ClientFrame(
            63006, 0, self.game._highest_server_index, b'\xff', 8,
        ))

        self.assertEqual(replies, ())
        self.assertEqual(self.game._state, 'initialized')
        self.assertEqual(self.game._auxiliary_push_count, 1)
        self.assertEqual(self.game.events[-1].code, 'formation_push_payload_unrecognized')
        self.assertEqual((self.game._last_request_index, self.game._last_ack,
                          self.game._highest_server_index, self.game._next_server_index),
                         (before_sequence[0], before_sequence[2],
                          before_sequence[2], before_sequence[3]))
        self.assertEqual(self.plan._settings_store.snapshot(), before_settings)
        self.assertEqual(Path(self.plan._settings_store._path).read_bytes(), before_bytes)
        self.assertNotIn(mode.REPLAY_KEY, before_projectors)
        self.assertNotIn(mode.REPLAY_KEY,
                         self.plan._sqlite_runtime.role_state['gear_projectors'])

        response, _frames = self.call(
            18010, {'hero_id_list': [1084], 'beacon_id_list': [], 'difficulty': 1},
        )
        self.assertEqual(response['result'], 0)
        self.assertEqual(self.game._state, 'initialized')

    def report(self, *, outcome=1, hp=None, kills=None):
        session = self.plan._battle_sessions.current()
        peer = ('fixture', 1)
        self.plan._battle_sessions.ready(peer, session.player_id, session.battle_id)
        self.plan._battle_sessions.accept_report(peer, ModeReport(session.battle_id,
            session.player_id, outcome, 120000, (60001,), (1,), characters=hp, enemy_dead_num=kills))
        return session

    def test_start_battle_exact_hp_claim_and_cold_receipts(self):
        self.start()
        self.assertEqual(self.plan._sqlite_runtime.task_state['projector'].tasks[100007]['progress'], 0)
        session = self.enter()
        self.report(hp=((1084, 25, 100),), kills=3)
        reply, frames = self.call(54032, {'battle_id': session.battle_id})
        self.assertEqual(reply['result'], 0)
        self.assertEqual(self.current()._state['run']['heroes'][0]['health'], 25)
        self.assertEqual(self.current()._state['lifetime']['kills'], 3)
        self.assertEqual(self.current()._state['run']['pending']['kind'], 'reward')
        self.assertEqual(self.plan._sqlite_runtime.task_state['projector'].tasks[100007]['progress'], 0)
        before = self.auth.summary(self.plan)
        reply, frames = self.call(54032, {'battle_id': session.battle_id})
        self.assertEqual(reply['result'], 0)
        self.assertEqual([frame.command for frame in frames], [54033])
        self.assertEqual(self.auth.summary(self.plan), before)
        response, frames = self.call(18018, {})
        self.assertEqual(response['result'], 0)
        note = next(frame for frame in frames if frame.command == 28007)
        updates = self.plan._codec.decode('p28_pb.sc_28007', note.body)['progress_list']
        self.assertIn({'id': 100007, 'progress': 1, 'complete_flag': 0, 'expired_timestamp': 0}, updates)
        self.assertEqual(self.plan._sqlite_runtime.task_state['projector'].tasks[100007]['progress'], 1)
        self.assertEqual(self.plan._sqlite_runtime.role_state['task_projector'].tasks[100007]['progress'], 1)
        self.assertEqual(self.call(28010, {'id': 100007})[0]['result'], 0)
        receipts = self.plan._settings_store.backend._conn.execute(
            "SELECT count(*) FROM claim_receipts WHERE family='polyhedron_run'").fetchone()[0]
        self.assertEqual(receipts, 1)
        before = self.auth.summary(self.plan)
        self.assertEqual(self.call(18018, {})[0]['result'], 0)
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertEqual(self.call(66000, {'type': 1})[0]['result'], 0)
        state = self.current().private_state_dto()
        self.cold()
        self.assertEqual(self.current().private_state_dto(), state)
        self.assertEqual(self.call(66000, {'type': 1})[0]['result'], 2)
        before = self.auth.summary(self.plan)
        repeated, _ = self.call(28010, {'id': 100007})
        self.assertEqual(repeated['result'], 0)
        self.assertEqual(repeated.get('reward_list', []), [])
        self.assertEqual(self.auth.summary(self.plan), before)
        from v5_server.business.h09_confirmed_effects import verify_reconstruction
        self.assertGreater(verify_reconstruction(self.plan._settings_store.backend)['commits'], 0)

    def test_cold_lease_renewal_rejects_old_bid_attempt_and_node(self):
        self.start()
        old = self.enter()
        identity = deepcopy(self.current()._state['run']['latest'])
        self.cold()
        self.assertIsNone(self.plan._battle_sessions.current())
        before = self.auth.summary(self.plan)
        self.assertEqual(self.call(54032, {'battle_id': old.battle_id})[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), before)
        new = self.enter()
        latest = self.current()._state['run']['latest']
        self.assertNotEqual(new.battle_id, old.battle_id)
        self.assertEqual(latest['attempt'], identity['attempt'] + 1)
        before = self.auth.summary(self.plan)
        state = self.current().private_state_dto()
        self.assertEqual(self.call(54032, {'battle_id': old.battle_id})[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertEqual(self.current().private_state_dto(), state)
        self.report(hp=((1084, 50, 100),))
        self.assertEqual(self.call(54032, {'battle_id': new.battle_id})[0]['result'], 0)
        self.assertEqual(self.call(18012, {'index': 1})[0]['result'], 0)
        before = self.auth.summary(self.plan)
        self.assertEqual(self.call(54032, {'battle_id': new.battle_id})[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), before)

    def test_real_week_participation_rearms_and_has_distinct_claim_receipts(self):
        self.start()
        self.assertEqual(self.call(18018, {})[0]['result'], 0)
        self.assertEqual(self.call(28010, {'id': 100007})[0]['result'], 0)
        store = self.plan._settings_store.backend
        old_receipts = store._conn.execute(
            "SELECT receipt_key FROM claim_receipts WHERE family='task_reward_weekly'").fetchall()
        self.assertEqual(len(old_receipts), 1)
        self.auth.NOW = self.current()._state['period_start'] + 7*86400
        self.assertEqual(self.call(18016, {})[0]['result'], 0)
        self.assertEqual(self.plan._sqlite_runtime.task_state['projector'].tasks[100007]['progress'], 0)
        self.assertEqual(self.plan._sqlite_runtime.task_state['projector'].tasks[100007]['complete_flag'], 0)
        before = self.auth.summary(self.plan)
        self.assertEqual(self.call(28010, {'id': 100007})[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), before)
        self.start()
        self.assertEqual(self.call(18018, {})[0]['result'], 0)
        self.assertEqual(self.call(28010, {'id': 100007})[0]['result'], 0)
        receipts = store._conn.execute(
            "SELECT receipt_key FROM claim_receipts WHERE family='task_reward_weekly'").fetchall()
        self.assertEqual(len(receipts), 2)
        self.assertTrue(set(old_receipts) < set(receipts))
        self.cold()
        before = self.auth.summary(self.plan)
        response, _ = self.call(28010, {'id': 100007})
        self.assertEqual(response['result'], 0)
        self.assertEqual(response.get('reward_list', []), [])
        self.assertEqual(self.auth.summary(self.plan), before)

    def test_full_natural_route_including_interaction_scenes(self):
        self.start()
        observed = set()
        for _ in range(200):
            if self.current()._state['run']['state'] != 2:
                break
            run = self.current()._state['run']
            kind = run['pending']['kind']; observed.add(kind)
            session = self.enter() if run['latest'] is None else self.plan._battle_sessions.current()
            if kind == 'battle':
                self.report()
                self.assertEqual(self.call(54032, {'battle_id': session.battle_id})[0]['result'], 0)
            elif kind == 'reward':
                self.assertEqual(self.call(18012, {'index': 1})[0]['result'], 0)
            elif kind == 'gate':
                self.assertEqual(self.call(18014, {'index': 2 if run['tier'] in (1001, 1002) else 1})[0]['result'], 0)
            elif kind == 'recruit':
                self.assertEqual(self.call(18020, {'hero_id': run['stage']['params'][2]})[0]['result'], 0)
            elif kind == 'shop':
                command = 18022 if run['stage']['shop']['item_list'][0]['is_available'] else 18014
                self.assertEqual(self.call(command, {'index': 1})[0]['result'], 0)
            else:
                self.fail(kind)
        else:
            self.fail('natural route exceeded finite interaction budget')
        self.assertEqual(observed, {'battle', 'reward', 'gate', 'recruit', 'shop'})
        self.assertEqual(self.current()._state['run']['tier'], 3010)
        self.assertEqual(self.current()._state['cleared_difficulties'], [1])
        self.assertNotIn('healthy_difficulty', self.current()._state['lifetime'])
        self.assertEqual(self.plan._settings_store.backend._conn.execute(
            "SELECT count(*) FROM claim_receipts WHERE family='polyhedron_run'").fetchone()[0], 1)
