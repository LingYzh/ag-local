"""Generated private SQL account, real codec/routes; synthetic battle reports."""
from collections import deque
from copy import deepcopy
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h09_warchess as chess
from v5_server.business.h08_battle_session import BattleSessions
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.network.battle_report import ModeReport
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame, FramingError


class WarChessBattleSqlTests(TestCase):
    def setUp(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'warchess_battle_fixture'}
        exec(compile(source, 'warchess_battle_fixture', 'exec'), ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        self.auth = ns['auth']; self.previous_time = self.auth.NOW
        self.addCleanup(setattr, self.auth, 'NOW', self.previous_time)
        self.auth.NOW = ns['NOW']
        self.path, _, self.inputs, self.config = ns['prepare'](True)
        self.plan, self.session = self.auth.make_plan(self.inputs, self.config, self.path / 'save.sqlite3')
        self.addCleanup(lambda: self.plan.close())
        self._ids = count(2**40)
        self.open()

    def open(self):
        self.game, self.broker = self.auth.authenticate(self.plan, self.session)
        self.index = 0
        self.plan._battle_sessions = BattleSessions(
            lambda owner: owner is self.game, id_factory=lambda: next(self._ids))
        self.plan._battle_udp_port = 32100
        frames = self.handle(ClientFrame(10200, 0, 0, b'', 8))
        self.game.responses_sent(frames)

    def reconnect(self):
        self.game.close(); self.open()

    def cold(self):
        self.game.close(); self.plan.close()
        with self.auth.forbid_scan()[0], self.auth.forbid_scan()[1], \
                patch.object(chess.secrets, 'randbelow', side_effect=AssertionError('cold RNG')):
            self.plan, self.session = self.auth.make_plan(self.inputs, self.config, self.path / 'save.sqlite3')
            self.open()

    def handle(self, frame):
        with self.auth.forbid_scan()[0], self.auth.forbid_scan()[1]:
            return self.game.handle(frame)

    def call(self, command, request):
        package = 54 if command in (54030, 54032) else 49
        self.index += 1
        body = self.plan._codec.encode(f'p{package}_pb.cs_{command}', request)
        frames = self.handle(ClientFrame(command, self.index, self.game._highest_server_index, body, 8))
        self.game.responses_sent(frames)
        response = next(frame for frame in frames if frame.command == command + 1)
        return self.plan._codec.decode(f'p{package}_pb.sc_{command+1}', response.body), frames

    def projector(self):
        return self.plan._sqlite_runtime.role_state['gear_projectors'][chess.REPLAY_KEY]

    def path_to(self, target):
        projector = self.projector(); origin = chess.position(projector._run['map']['pos'])
        queue = deque([(origin, [])]); seen = {origin}
        native = chess.rules.MAPS['4040101']
        while queue:
            current, path = queue.popleft()
            if current == target or (target[0]-current[0], target[1]-current[1]) in chess.rules.DIRECTIONS:
                return path
            for dx, dz in chess.rules.DIRECTIONS:
                nxt = current[0]+dx, current[1]+dz
                if nxt in seen or f'{nxt[0]},{nxt[1]}' not in native['tiles']:
                    continue
                if projector._hex(projector._grid(nxt))['move'] <= 0:
                    continue
                seen.add(nxt); queue.append((nxt, path+[nxt]))
        return None

    def approach(self, target):
        for _ in range(30):
            path = self.path_to(target); self.assertIsNotNone(path)
            if not path:
                return
            self.assertEqual(self.call(49004, {'path': [chess.pos(*pos) for pos in path]})[0]['result'], 0)
        self.fail('could not reach target')

    def common(self):
        run = self.projector()._run; pending = run['pending']
        own = self.plan._sqlite_runtime.role_state['own']
        hero = next(row['hero_base_info']['id'] for row in own['hero_info_list'] if row.get('unlock') == 1)
        return {'type': 15, 'dest': pending['stage_id'], 'activity_id': 0,
            'battle_times': 1, 'index': pending['pos'][1]*26+pending['pos'][0]+1,
            'battle_vs': 305, 'cooperate_unique_skill_id': 0, 'cooperate_unique_skill_level': 0,
            'hero_list': [{'hero_id': hero, 'owner_id': 0, 'hero_type': 1}],
            'mimir_info': [{'mimir_id': 0, 'hero_id': 0}]}

    def enter(self):
        response, frames = self.call(54030, {'common_info': self.common(), 'is_restarted_battle': 0})
        self.assertEqual(response['result'], 0)
        self.assertTrue({54031, 54003, 54007}.issubset({frame.command for frame in frames}))
        return self.plan._battle_sessions.current()

    def report(self, outcome=1, *, characters=None):
        battle = self.plan._battle_sessions.current(); peer = ('fixture', 1)
        self.plan._battle_sessions.ready(peer, battle.player_id, battle.battle_id)
        self.plan._battle_sessions.accept_report(peer, ModeReport(
            battle.battle_id, battle.player_id, outcome, 120000, (60001,), (1,), 0, characters))
        return battle

    def test_opted_in_health_requires_exact_team_and_survives_cold(self):
        self.assertEqual(self.call(49002, {'chapter_id': 4040101})[0]['result'], 0)
        self.approach((18, 3))
        self.assertEqual(self.call(49006, {'pos': chess.pos(18, 3), 'param': 0, 'type': 1})[0]['result'], 0)
        self.approach((18, 4))
        self.assertEqual(self.call(49006, {'pos': chess.pos(18, 4), 'param': 0, 'type': 1})[0]['result'], 0)
        self.assertEqual(self.projector()._run['pending']['kind'], 'battle')
        battle = self.enter(); hero = battle.hero_ids[0]
        self.report(characters=((999999, 1, 100),))
        before = self.auth.summary(self.plan); state = self.projector().private_state_dto()
        self.assertEqual(self.call(54032, {'battle_id': battle.battle_id})[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertEqual(self.projector().private_state_dto(), state)
        self.reconnect(); battle = self.enter(); self.report(characters=((hero, 100, 400),))
        reply, frames = self.call(54032, {'battle_id': battle.battle_id})
        self.assertEqual(reply['result'], 0)
        health = self.plan._codec.decode('p49_pb.sc_49013', next(frame.body for frame in frames if frame.command == 49013))
        self.assertEqual(health['hp_list'], [{'id': hero, 'hp': 2500}])
        self.cold()
        self.assertEqual(self.projector()._run['map']['hp_list'], [{'id': hero, 'hp': 2500}])
        from v5_server.business.h09_confirmed_effects import verify_reconstruction
        self.assertGreater(verify_reconstruction(self.plan._settings_store.backend)['commits'], 0)

    def failure_checks(self, command, request, necessary_command):
        from v5_server.business import h07_account_snapshot as account
        original_body = self.plan._codec.encode; original_frame = account.encode_server_frame
        package = 17 if necessary_command == 17023 else 49 if necessary_command < 50000 else 54
        def fail_body(message, payload):
            if message == f'p{package}_pb.sc_{necessary_command}':
                raise CodecError('injected-required-body')
            return original_body(message, payload)
        def fail_frame(frame):
            if frame.command == necessary_command:
                raise FramingError('injected-required-frame')
            return original_frame(frame)
        for failed in (patch.object(self.plan._codec, 'encode', side_effect=fail_body),
                       patch.object(account, 'encode_server_frame', side_effect=fail_frame),
                       patch.object(self.plan._settings_store.backend, 'commit', side_effect=StoreError('injected-sql'))):
            before = self.auth.summary(self.plan)
            state = self.projector().private_state_dto()
            with failed, self.assertRaises((InitializationError, CodecError, FramingError, StoreError)):
                self.call(command, request)
            self.assertEqual(self.auth.summary(self.plan), before)
            self.assertEqual(self.projector().private_state_dto(), state)
            self.reconnect()
            # A fresh battle attempt replaces a lost transient UDP lease.
            if command == 54032:
                battle = self.enter(); self.report()
                request = {'battle_id': battle.battle_id}

    def test_natural_first_map_cold_attempts_and_permanent_chests(self, *, expected_chests=5):
        self.assertEqual(self.call(49002, {'chapter_id': 4040101})[0]['result'], 0)
        processed = set(); battles = 0; first = True; first_chest = True; stale_receipt_checked = False
        for _ in range(180):
            projector = self.projector(); native = chess.rules.MAPS['4040101']; candidates = []
            for key in native['tiles']:
                target = tuple(map(int, key.split(','))); grid = projector._grid(target)
                signature = target, grid['tag'], grid['status']
                if signature in processed or projector._hex(grid)['interact'] != 1:
                    continue
                if ('10206' in repr(projector._actions(target)) and not any(
                        chess.CFG['items'][str(i)]['identify_buff'] for i in projector._run['map']['bag']['artifact'])):
                    continue
                path = self.path_to(target)
                if path is not None:
                    candidates.append((len(path), target, signature))
            if not candidates:
                break
            _, target, signature = min(candidates); processed.add(signature); self.approach(target)
            actions = repr(self.projector()._actions(target))
            if first_chest and expected_chests and ('10203' in actions or '10204' in actions):
                request = {'pos': chess.pos(*target), 'param': 0, 'type': 1}
                self.failure_checks(49006, request, 17023)
                self.failure_checks(49006, request, 49007)
                first_chest = False
            self.assertEqual(self.call(49006, {'pos': chess.pos(*target), 'param': 0, 'type': 1})[0]['result'], 0)
            settled = self.plan._battle_sessions.current()
            if not stale_receipt_checked and settled is not None and settled.settled:
                before = self.auth.summary(self.plan)
                self.assertEqual(self.call(54032, {'battle_id': settled.battle_id})[0]['result'], 2)
                self.assertEqual(self.auth.summary(self.plan), before)
                stale_receipt_checked = True
            pending = self.projector()._run['pending']
            if pending and pending['kind'] == 'battle':
                if first:
                    before = self.auth.summary(self.plan)
                    wrong = self.common(); wrong['index'] += 1
                    self.assertEqual(self.call(54030, {'common_info': wrong, 'is_restarted_battle': 0})[0]['result'], 2)
                    self.assertEqual(self.auth.summary(self.plan), before)
                    self.failure_checks(54030, {'common_info': self.common(), 'is_restarted_battle': 0}, 54007)
                    old = self.enter(); old_id = old.battle_id
                    self.cold(); fresh = self.enter(); self.assertNotEqual(fresh.battle_id, old_id)
                    self.assertEqual(self.call(54032, {'battle_id': old_id})[0]['result'], 2)
                    self.report(3)
                    self.assertEqual(self.call(54032, {'battle_id': fresh.battle_id})[0]['result'], 0)
                    self.assertEqual(self.projector()._run['pending']['kind'], 'battle')
                    self.reconnect()
                    entry = self.enter(); self.report()
                    self.failure_checks(54032, {'battle_id': entry.battle_id}, 54033)
                    first = False
                    battle = self.plan._battle_sessions.current()
                else:
                    battle = self.enter(); self.report()
                before = self.auth.summary(self.plan)
                response, frames = self.call(54032, {'battle_id': battle.battle_id})
                self.assertEqual(response['result'], 0)
                self.assertEqual(self.auth.summary(self.plan)['revision'], before['revision'] + 1)
                after = self.auth.summary(self.plan)
                response, retry = self.call(54032, {'battle_id': battle.battle_id})
                self.assertEqual(response['result'], 0)
                self.assertEqual([frame.command for frame in retry], [54033])
                self.assertEqual(self.auth.summary(self.plan), after)
                battles += 1
            elif pending and pending['kind'] == 'artifact':
                self.assertEqual(self.call(49006, {'pos': chess.pos(*target),
                    'param': pending['choices'][0], 'type': 1})[0]['result'], 0)
            elif pending and pending['kind'] == 'purify':
                debuff = next(i for i in self.projector()._run['map']['bag']['artifact']
                              if chess.CFG['items'][str(i)]['identify_buff'])
                self.assertEqual(self.call(49006, {'pos': chess.pos(*target), 'param': debuff, 'type': 1})[0]['result'], 0)
            elif pending:
                self.fail(('unsupported pending', pending))
        self.assertEqual(battles, 14)
        self.assertEqual(self.projector()._progress(), 100)
        index = self.plan._settings_store.backend.index_map('warchess-chests:4040101')
        self.assertEqual(len(index), expected_chests)
        self.assertEqual(self.projector()._run['map']['hp_list'], [])
        before = self.auth.summary(self.plan)
        self.cold(); self.assertEqual(self.auth.summary(self.plan), before)
        self.assertEqual(self.projector()._progress(), 100)
        self.assertEqual(self.call(49008, {})[0]['result'], 0)
        self.assertEqual(self.call(49002, {'chapter_id': 4040101})[0]['result'], 0)
        self.assertEqual(self.projector()._progress(), 100)
        self.assertEqual(len(self.plan._settings_store.backend.index_map('warchess-chests:4040101')), expected_chests)
        from v5_server.business.h09_confirmed_effects import verify_reconstruction
        self.assertGreater(verify_reconstruction(self.plan._settings_store.backend)['commits'], 20)
