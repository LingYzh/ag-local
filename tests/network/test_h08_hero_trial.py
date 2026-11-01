from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from v5_server.business import h08_hero_trial as trial
from v5_server.business.h08_battle_player import build_hero_trial_player, BattlePlayerError
from v5_server.business.h08_battle_session import BattleSessions, BattleSessionError
from v5_server.network.battle_report import PrologueReport

sys.path.insert(0, str(Path(__file__).parent))
import test_h08_prologue_rpc as prologue
from v5_server.business import h07_gear_rpc
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


def common():
    return {'type': 13, 'dest': 4031170, 'activity_id': 0, 'battle_times': 1,
            'index': 0, 'battle_vs': 305, 'cooperate_unique_skill_id': 0,
            'cooperate_unique_skill_level': 1,
            'hero_list': [{'hero_id': 117001, 'owner_id': 0, 'hero_type': 2}],
            'mimir_info': [{'mimir_id': 0, 'hero_id': 0}]}


class HeroTrialTests(unittest.TestCase):
    def setUp(self):
        self.values = {47003: {'hero_teaching_list': [{'hero_id': 1170, 'stage_list': []}]},
                       15009: {'currency_list': [{'id': 1, 'num': 5}, {'id': 2, 'num': 10}]},
                       12009: {'user_level': 42}}

    def test_npc_card_and_ownership_validation(self):
        result = build_hero_trial_player(self.values, common(), 123, channel=1, server=2)
        card = result['player_info']['player_battle_info']['hero_list'][0]
        self.assertEqual((card['hero_base_info']['id'], card['hero_type']), (117001, 2))
        self.assertEqual([s['skill_level'] for s in card['hero_base_info']['skill']], [35]*5+[1])
        bad = common(); bad['hero_list'][0]['owner_id'] = 123
        with self.assertRaises(BattlePlayerError):
            build_hero_trial_player(self.values, bad, 123, channel=1, server=2)

    def test_first_clear_replay_and_atomic_wallet(self):
        tx = trial.make_transaction(77, 1000)
        original = deepcopy(self.values)
        projector = trial.Projector(self.values)
        wallet, sources = {1: 5, 2: 10}, {1: 15009, 2: 15009}
        self.assertEqual(projector.apply(tx, {}, self.values, wallet, sources), list(trial.REWARDS))
        self.assertEqual(wallet, {1: 35, 2: 3010})
        projected = projector.render_into(deepcopy(self.values))
        self.assertFalse(trial.can_enter(projected))
        self.assertEqual(self.values, original)
        with self.assertRaises(ValueError):
            projector.apply(tx, {}, self.values, wallet, sources)
        self.assertEqual(wallet, {1: 35, 2: 3010})
        projector = trial.Projector(self.values)
        invalid_wallet = {1: 5, 2: 0xffffffff}
        with self.assertRaises(ValueError):
            projector.apply(tx, {}, self.values, invalid_wallet, sources)
        self.assertEqual(invalid_wallet, {1: 5, 2: 0xffffffff})
        self.assertTrue(trial.can_enter(projector.render_into(deepcopy(self.values))))

    def test_session_owner_and_peer(self):
        owner = object(); sessions = BattleSessions(lambda x: x is owner, id_factory=lambda: 77)
        session = sessions.issue(owner, 123, stage_id=trial.STAGE, mode='hero_trial')
        with self.assertRaises(BattleSessionError):
            sessions.owned(object(), 77)
        sessions.ready(('udp', 1), 123, 77)
        report = PrologueReport(77, 123, 1, 1000, (1,), (1,))
        with self.assertRaises(BattleSessionError):
            sessions.accept_report(('udp', 2), report)
        sessions.accept_report(('udp', 1), report)
        sessions.mark_settled(session, ())

    def test_rpc_settlement_replay_and_initialization(self):
        original = prologue._prologue_values
        def fixture(*args, **kwargs):
            values = original(*args, **kwargs)
            values[47003] = {'hero_teaching_list': []}
            values[28001]['assignment_list'] = [
                {'id': ident, 'progress': 0, 'complete_flag': 0, 'expired_timestamp': 0}
                for ident in (6002, 6004)]
            return values
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        with patch.object(prologue, '_prologue_values', side_effect=fixture):
            codec = Codec(prologue._SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
            harness = prologue._PrologueRpcHarness(Path(directory.name) / 'settings.json', codec)
            self.addCleanup(harness.plan._settings_store.close)
            entry = harness.request(54030, {'common_info': common(), 'is_restarted_battle': 0})
            self.assertEqual([frame.command for frame in entry], [54031, 54003, 54007])
            session = harness.plan._battle_sessions.current()
            harness.attach_report(session)
            result = harness.settle(session.battle_id)
            self.assertEqual(result[-1].command, 54033)
            self.assertEqual(codec.decode('p54_pb.sc_54033', result[-1].body)['result'], 0)
            task_frame = next(frame for frame in result if frame.command == 28007)
            tasks = codec.decode('p28_pb.sc_28007', task_frame.body)['progress_list']
            self.assertEqual({row['id']: row['progress'] for row in tasks}, {6002: 1, 6004: 1})
            self.assertEqual(harness.plan._settings_store.snapshot()['revision'], 1)
            repeated = harness.settle(session.battle_id)
            self.assertEqual(codec.decode('p54_pb.sc_54033', repeated[-1].body)['result'], 0)
            self.assertEqual(harness.plan._settings_store.snapshot()['revision'], 1)
            values = harness.plan._provider_values(harness.plan._now())
            state = dict((item[0], value) for item, value in zip(harness.plan._items, values))
            self.assertFalse(trial.can_enter(state))
            repeat_entry = harness.request(54030, {'common_info': common(), 'is_restarted_battle': 0})
            self.assertEqual(codec.decode('p54_pb.sc_54031', repeat_entry[0].body)['result'], 0)
            repeated_session = harness.plan._battle_sessions.current()
            harness.attach_report(repeated_session, outcome=3)
            exited = harness.settle(repeated_session.battle_id)
            self.assertEqual([frame.command for frame in exited], [54033])
            result = codec.decode('p54_pb.sc_54033', exited[0].body)
            self.assertEqual((result['result'], result['battle_result']['result'],
                              result['battle_result']['clear_times']), (0, 3, 0))
            self.assertEqual(harness.plan._settings_store.snapshot()['revision'], 1)
            before_unsupported = harness.plan._settings_store.snapshot()
            harness.request(54030, {'common_info': common(), 'is_restarted_battle': 0})
            unsupported = harness.plan._battle_sessions.current()
            harness.attach_report(unsupported, outcome=1)
            refused = harness.settle(unsupported.battle_id)
            self.assertEqual(codec.decode('p54_pb.sc_54033', refused[0].body), {'result': 2})
            self.assertEqual(harness.plan._settings_store.snapshot(), before_unsupported)
            self.assertEqual(harness.connection._state, 'initialized')
            harness.plan._settings_store.close()
            reopened = prologue._PrologueRpcHarness(Path(directory.name) / 'settings.json', codec)
            self.addCleanup(reopened.plan._settings_store.close)
            values = reopened.plan._provider_values(reopened.plan._now())
            state = dict((item[0], value) for item, value in zip(reopened.plan._items, values))
            self.assertFalse(trial.can_enter(state))
            self.assertEqual({row['id']: row['progress'] for row in state[28001]['assignment_list']
                              if row['id'] in (6002, 6004)}, {6002: 1, 6004: 1})
            self.assertEqual(reopened.plan._settings_store.snapshot()['revision'], 1)

    def test_exit_success_and_repeated_receipt_keep_save(self):
        original = prologue._prologue_values
        def fixture(*args, **kwargs):
            values = original(*args, **kwargs)
            values[47003] = {'hero_teaching_list': []}
            return values
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        with patch.object(prologue, '_prologue_values', side_effect=fixture):
            codec = Codec(prologue._SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
            harness = prologue._PrologueRpcHarness(Path(directory.name) / 'settings.json', codec)
            self.addCleanup(harness.plan._settings_store.close)
            harness.request(54030, {'common_info': common(), 'is_restarted_battle': 0})
            session = harness.plan._battle_sessions.current()
            harness.attach_report(session, outcome=3)
            response = harness.settle(session.battle_id)
            result = codec.decode('p54_pb.sc_54033', response[0].body)
            self.assertEqual((result['result'], result['battle_result']['result'],
                              result['battle_result']['clear_times']), (0, 3, 0))
            self.assertNotIn('all_drop_list', result['battle_result'])
            repeated = harness.settle(session.battle_id)
            self.assertEqual(codec.decode('p54_pb.sc_54033', repeated[0].body), result)
            self.assertEqual(harness.plan._settings_store.snapshot()['revision'], 0)
            self.assertEqual(harness.connection._state, 'initialized')


if __name__ == '__main__':
    unittest.main()
