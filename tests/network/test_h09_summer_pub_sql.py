"""Authenticated fixed-wire SummerPub requests on a disposable legacy provider."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from v5_server.business import h09_summer_pub as game
from v5_server.business.h09_summer_pub_adapter import current
from v5_server.business.h09_sqlite_store import StoreError, canonical
from v5_server.business.h07_initialization import InitializationError
from v5_server.network.framing import ClientFrame
from tests.network import test_h09_vehicle_ball_sql as fixture


class SummerSql(unittest.TestCase):
    setUp = fixture.VehicleBallSqlTests.setUp
    _make_plan = fixture.VehicleBallSqlTests._make_plan
    handle = fixture.VehicleBallSqlTests.handle
    call = fixture.VehicleBallSqlTests.call
    seed = {'time_state': 1, 'battle_stage_list': [4030101, 4030102, 4030103]}

    def _inject_seed_provider(self, plan, _):
        if self._testMethodName == 'test_natural_route_from_empty_activity':
            self.seed = {'time_state': 1}
            return
        records = [dict(row) for row in plan._provider_records if row['command'] != 89011]
        records.append({'command': 89011, 'message': 'p89_pb.sc_89011', 'values': deepcopy(self.seed)})
        plan._provider_records = tuple(records)
        plan._items = tuple(row for row in plan._items if row[0] != 89011) + ((89011, 'snapshot', 'p89_pb.sc_89011'),)

    def open(self, expected=None):
        self.game, self.broker = self.auth.authenticate(self.plan, self.session)
        self.index = 0
        frames = self.handle(ClientFrame(10200, 0, 0, b'', 8))
        self.game.responses_sent(frames)
        messages = [frame.command for frame in frames]
        self.assertEqual(messages.count(89011), 1)
        self.assertLess(messages.index(89011), messages.index(10201))
        activities = self.plan._codec.decode('p11_pb.sc_11001', frames[messages.index(11001)].body)['activity_list']
        resident = [row for row in activities if row['activity_id'] == game.ACTIVITY_ID]
        self.assertEqual(len(resident), 1)
        self.assertEqual((resident[0]['template'], resident[0]['state']), (391, 1))
        self.assertEqual(self.plan._codec.decode('p89_pb.sc_89011', frames[messages.index(89011)].body),
                         self.seed if expected is None else expected)

    def cold(self):
        expected = deepcopy(current(self.plan))
        self.game.close()
        self.plan.close()
        self.plan, self.session = self._make_plan('save.sqlite3', self.seed)
        self.open(expected)

    def test_natural_route_from_empty_activity(self):
        from v5_server.business.h08_battle_session import BattleSessions
        from v5_server.business.h09_summer_pub_teams import TEAMS
        from v5_server.network.battle_endpoint import BattleEndpoint
        from tests.network.test_h09_skuld_sql import SkuldSqlTests
        sessions = BattleSessions(lambda owner: owner is self.game, id_factory=lambda: next(self.ids))
        self.plan._battle_sessions = sessions
        self.plan._battle_udp_port = 32100
        self.endpoint = BattleEndpoint(sessions)
        def rpc(command, body):
            result, packets, _ = self.call(command, body)
            self.assertEqual(result['result'], 0, (command, body))
            return result, packets
        cleared, first = [], {}
        for level, cfg in sorted(game.LEVELS.items()):
            if level < 4030101:
                continue
            stage = cfg['stages'][0]
            if cfg['type'] == 1:
                if game.BATTLES[stage]['tag'] == 2:
                    rpc(54034, {'stage_id': stage, 'activity_id': 0})
                else:
                    common = {'type': 87, 'activity_id': game.ACTIVITY_ID, 'dest': level,
                              'battle_times': 1, 'battle_vs': 305, 'index': 0,
                              'cooperate_unique_skill_id': 0, 'cooperate_unique_skill_level': 1,
                              'hero_list': [{'hero_id': template, 'hero_type': 2} for _, template in TEAMS[stage]]}
                    _, packets = rpc(54030, {'common_info': common, 'is_restarted_battle': 0})
                    player = self.plan._codec.decode('p54_pb.sc_54003', next(p.body for p in packets if p.command == 54003))
                    self.assertEqual([card['hero_base_info']['id'] for card in player['player_info']['player_battle_info']['hero_list']],
                                     [template for _, template in TEAMS[stage]])
                    lease = sessions.current()
                    key, peer = SkuldSqlTests._ready(self, lease)
                    SkuldSqlTests._report(self, lease, key=key, peer=peer)
                lease = sessions.current()
                result, _ = rpc(54032, {'battle_id': lease.battle_id})
                self.assertEqual(result['battle_result']['dest'], level)
                cleared.append((stage, lease.battle_id))
                frozen = self.auth.summary(self.plan)
                repeat, _ = rpc(54032, {'battle_id': lease.battle_id})
                self.assertFalse(repeat['battle_result'].get('all_drop_list'))
                self.assertEqual(self.auth.summary(self.plan), frozen)
            elif cfg['type'] == 2:
                for sub in cfg['stages']:
                    rpc(89002, {'activity_id': game.ACTIVITY_ID, 'stage_id': level, 'sub_stage_id': sub,
                                'result': 1, 'illustrated': game.BALLS[sub]['illustrations']})
            else:
                rpc(89006, {'activity_id': game.ACTIVITY_ID, 'stage_id': stage, 'stage': 2})
            if cfg['rewards']:
                first[level] = [{'id': item, 'num': amount} for item, amount in cfg['rewards']]
        for dish in game.COOKS:
            rpc(89006, {'activity_id': game.ACTIVITY_ID, 'stage_id': dish, 'stage': 2})
        self.assertTrue(all(game.passed(current(self.plan), level) for level in game.LEVELS))
        from v5_server.business.h07_task_rewards import SUMMER_FRESH_IDS, TASK_RULES
        tasks = self.plan._sqlite_runtime.task_state['projector'].tasks
        for ident in SUMMER_FRESH_IDS:
            self.assertEqual(tasks[ident]['progress'], TASK_RULES[ident][1], ident)
        earned = {ident: rpc(28010, {'id': ident})[0]['reward_list'] for ident in sorted(SUMMER_FRESH_IDS)}
        self.assertTrue(all(earned.values()))
        self.cold()
        self.plan._battle_sessions = BattleSessions(lambda owner: owner is self.game)
        frozen = self.auth.summary(self.plan)
        for ident in sorted(earned):
            self.assertFalse(rpc(28010, {'id': ident})[0].get('reward_list'))
        self.assertEqual(len(cleared), 7)
        self.assertEqual(len(first), 15)
        for level, rewards in first.items():
            key = canonical(['summer-pub-first-v1', game.ACTIVITY_ID, level]).decode('ascii')
            self.assertEqual(self.plan._sqlite_runtime.store.receipt(key)['result']['items'], rewards)
        for _, ticket in cleared:
            self.assertEqual(self.call(54032, {'battle_id': ticket})[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), frozen)

    def test_native_contract_cold_fault_and_duplicate(self):
        def rpc(cmd, **body):
            reply, frames, _ = self.call(cmd, dict(body, activity_id=game.ACTIVITY_ID))
            self.assertEqual(reply, {'result': 0})
            self.assertNotIn(89011, [f.command for f in frames])
            return [f.command for f in frames]

        rpc(89008)
        self.assertEqual(current(self.plan)['time_state'], 2)
        rpc(89006, stage_id=10100, stage=2)
        body = dict(stage_id=4030104, sub_stage_id=40301, result=1, illustrated=[40301])
        before = self.auth.summary(self.plan)
        with patch.object(self.plan._settings_store.backend, 'commit', side_effect=StoreError('injected')) as fail, self.assertRaises((StoreError, InitializationError)):
            rpc(89002, **body)
        fail.assert_called_once()
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertNotIn(40301, current(self.plan).get('stage_list', []))
        self.cold()
        self.assertIn(17023, rpc(89002, **body))
        rpc(89004, ill_id=40301)
        self.cold()
        store = self.plan._settings_store.backend
        key = canonical(['summer-pub-first-v1', game.ACTIVITY_ID, 4030104]).decode('ascii')
        self.assertEqual(store.receipt(key)['result'], {'items': [{'id': 53165, 'num': 1}]})
        before = self.auth.summary(self.plan)
        self.assertEqual(rpc(89002, **body), [89003])
        self.assertEqual(rpc(89004, ill_id=40301), [89005])
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertEqual(current(self.plan)['illustrated'], [{'illustrated_id': 40301, 'view_state': 2}])
        task_id = 40301002
        result, _, _ = self.call(28010, {'id': task_id})
        self.assertEqual(result['result'], 0)
        self.assertTrue(result['reward_list'])
        self.cold()
        before = self.auth.summary(self.plan)
        result, _, _ = self.call(28010, {'id': task_id})
        self.assertEqual(result.get('reward_list', []), [])
        self.assertEqual(self.auth.summary(self.plan), before)


if __name__ == '__main__':
    unittest.main()
