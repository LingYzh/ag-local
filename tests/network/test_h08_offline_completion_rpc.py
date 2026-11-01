from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, ROOT / 'tests/network'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import test_h07_gear_rpc as helpers
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


class OfflineCompletionRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(helpers._SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _plan(self, path, values):
        return helpers.GearAtomicRpcTests._plan(self, path, values)

    def _connection(self, plan):
        return helpers.GearAtomicRpcTests._connection(self, plan)

    def _send(self, connection, command, request):
        return helpers.GearAtomicRpcTests._send(self, connection, command, request)

    @staticmethod
    def _project(plan):
        overlays = {}
        state = plan._role_projection(plan._now(), plan._settings_store.snapshot(),
            plan._base_balances, plan._base_sources, provider_overlays=overlays)
        return state, overlays

    def test_shop_read_interleaves_with_purchase_and_survives_cold_replay(self):
        values = {
            20009: {'shop_item_list': [
                {'shop_id': 14, 'refresh_times': 0, 'is_need_tag': True,
                 'goods_list': [{'goods_id': 14000004, 'buy_times': 0,
                                 'next_refresh_timestamp': 0}]},
                {'shop_id': 58, 'refresh_times': 0, 'is_need_tag': True, 'goods_list': []},
            ]},
            17009: {'material_list': [{'id': 41601, 'num': 100}, {'id': 81011, 'num': 7}]},
        }
        purchase = (20012, {'shop_id': 14, 'buy_source': 0, 'buy_goods_list': [
            {'buy_id': 14000004, 'buy_num': 1, 'buy_type': 0,
             'cost_items': [{'id': 41601, 'num': 5}]}]})
        directory = self.enterContext(tempfile.TemporaryDirectory())
        for purchase_first in (False, True):
            with self.subTest(purchase_first=purchase_first):
                path = Path(directory) / ('first.json' if purchase_first else 'last.json')
                plan = self._plan(path, deepcopy(values))
                connection = self._connection(plan)
                original_seed = deepcopy(plan._seed)
                before = self._project(plan)
                actions = [(20020, {'shop_id': 14}), purchase]
                if purchase_first:
                    actions.reverse()
                actions.append((20020, {'shop_id': 58}))
                for command, request in actions:
                    result, frames = self._send(connection, command, request)
                    self.assertEqual(result['result'], 0)
                    if command == 20020:
                        self.assertEqual([f.command for f in frames], [20021])
                warm = self._project(plan)
                shops = {s['shop_id']: s for s in warm[1][20009]['shop_item_list']}
                self.assertFalse(shops[14]['is_need_tag'])
                self.assertFalse(shops[58]['is_need_tag'])
                self.assertEqual(shops[14]['goods_list'][0]['buy_times'], 1)
                self.assertEqual(shops[14]['refresh_times'], 0)
                self.assertEqual(warm[0][1][41601], before[0][1][41601] - 5)
                self.assertEqual(warm[0][1][81011], before[0][1][81011] + 1)
                self.assertEqual(warm[0][0], before[0][0])
                self.assertEqual(plan._seed, original_seed)
                committed = path.read_bytes()
                for ident, expected in ((14, 0), (58, 0), (999, 2)):
                    self.assertEqual(self._send(connection, 20020, {'shop_id': ident})[0],
                                     {'result': expected})
                    self.assertEqual(path.read_bytes(), committed)
                    self.assertEqual(connection._state, 'initialized')
                self.assertEqual(len(plan._settings_store.snapshot()['role_transactions']), 3)
                plan._settings_store.close()
                cold = self._plan(path, deepcopy(values))
                self.assertEqual(self._project(cold), warm)
                self.assertEqual(path.read_bytes(), committed)

    def test_race_single_claim_updates_wallet_and_cold_flag_without_duplicate_rewards(self):
        from test_h07_task_reward_rpc import _values
        from v5_server.business import h08_race_collect_rules as rules
        values = _values()
        original_hero = values[14009]['hero_info_list'][0]
        hero_ids = [hero for hero, race in rules.HERO_RACE.items() if race == 1][:3]
        heroes = []
        for ident in hero_ids:
            row = deepcopy(original_hero)
            row['hero_base_info']['id'] = ident
            row['unlock'] = 1
            heroes.append(row)
        values[14009]['hero_info_list'] = heroes
        values[52025] = {'hero_race_collect': [
            {'race_type': 1, 'cnt_list': []}, {'race_type': 2, 'cnt_list': [3]}]}
        values[15009] = {'currency_list': [{'id': 2, 'num': 10000}]}
        values[17009] = {'material_list': [{'id': 40103, 'num': 4}]}
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / 'race.json'
        plan = self._plan(path, values)
        connection = self._connection(plan)
        before = self._project(plan)
        request = {'collect_info_list': [{'race_type': 1, 'cnt_list': [3]}]}
        result, frames = self._send(connection, 52022, request)
        self.assertEqual(result, {'result': 0, 'item_list': [
            {'id': 1, 'num': 30}, {'id': 40103, 'num': 1}, {'id': 2, 'num': 1000}]})
        self.assertEqual([f.command for f in frames], [17023, 52023])
        warm = self._project(plan)
        self.assertEqual(warm[0][0], before[0][0])
        self.assertEqual(warm[0][1], {1: 30, 2: 11000, 40103: 5})
        self.assertEqual(warm[1][52025], {'hero_race_collect': [
            {'race_type': 1, 'cnt_list': [3]}, {'race_type': 2, 'cnt_list': [3]}]})
        committed = path.read_bytes()
        for invalid in (request, {'collect_info_list': [{'race_type': 1, 'cnt_list': [6]}]},
                        {'collect_info_list': [{'race_type': 1, 'cnt_list': [3, 6]}]}):
            self.assertEqual(self._send(connection, 52022, invalid)[0]['result'], 2)
            self.assertEqual(path.read_bytes(), committed)
            self.assertEqual(connection._state, 'initialized')
        plan._settings_store.close()
        cold = self._plan(path, values)
        self.assertEqual(self._project(cold), warm)
        self.assertEqual(path.read_bytes(), committed)

    def test_read_preferences_and_cumulative_claims_preserve_seed_and_cold_state(self):
        from test_h08_battle_player import _minimum
        sequence_type = next(f.ref for f in self.codec.messages['p58_pb.sc_58195']
                             if f.name == 'sequence_list')
        sequence = _minimum(self.codec, sequence_type)
        sequence['pos'] = 1
        rogue = _minimum(self.codec, 'p88_pb.sc_88305')
        rogue.update(template_id=100001, unlock_collection=[1310001,1310002],
                     view_collection=[], collection_list=[])
        month = _minimum(self.codec,'p34_pb.sc_34101')
        month['is_expire_tip'] = 1
        values = {
            17027: {'version':2,'open_sign':False,'login_days':320},
            15009: {'currency_list':[{'id':2,'num':10000}]},
            17009: {'material_list':[]},
            30017: {'letter_list':[{'id':1000,'is_viewed':False}]},
            34101: month,
            58195: {'sequence_list':[sequence]},
            88305: rogue,
        }
        for command in (17027,30017,34101,58195,88305):
            self.codec.encode(f'p{command//1000}_pb.sc_{command}',values[command])
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / 'marks.json'
        plan = self._plan(path,values)
        connection = self._connection(plan)
        seed = deepcopy(plan._seed)
        actions = (
            (17028,{}),
            (30018,{'id':1000}),
            (88312,{'template_id':100001,'type':3,'colllection_id':[1310002]}),
            (58200,{'pos':1}),
            (34116,{}),
            (17030,{'id_list':[9,10]}),
            (17030,{'id_list':[11,12,13,14,15,16]}),
        )
        for command,request in actions:
            read_before = path.read_bytes() if command == 30018 else None
            response,frames = self._send(connection,command,request)
            self.assertEqual(response['result'],0,(command,response))
            self.assertEqual([f.command for f in frames],
                             [17023,command+1] if command == 17030 else [command+1])
            if command == 30018:
                self.assertNotEqual(path.read_bytes(),read_before)
            self.assertEqual(plan._seed,seed)
        warm = self._project(plan)
        self.assertEqual(warm[0][1],{2:10000,38:30,24:60,41201:60,30206:1})
        self.assertEqual(warm[1][17027],{'version':2,'open_sign':True,'login_days':320,
                                       'award_ids':[9,10,11,12,13,14,15,16]})
        self.assertTrue(warm[1][30017]['letter_list'][0]['is_viewed'])
        self.assertEqual(warm[1][88305]['view_collection'],[1310002])
        self.assertEqual(warm[1][88305]['collection_list'],[])
        self.assertEqual(warm[1][58195]['sequence_list'],[])
        self.assertEqual(warm[1][34101]['is_expire_tip'],0)
        committed = path.read_bytes()
        for command,request in (actions[0],actions[1],actions[2],actions[4]):
            self.assertEqual(self._send(connection,command,request)[0]['result'],0)
            self.assertEqual(path.read_bytes(),committed)
        for command,request in (actions[3],actions[5],
                (17030,{'id_list':[9,16]}),
                (88312,{'template_id':100001,'type':3,'colllection_id':[1310003]})):
            self.assertEqual(self._send(connection,command,request)[0]['result'],2)
            self.assertEqual(path.read_bytes(),committed)
            self.assertEqual(connection._state,'initialized')
        plan._settings_store.close()
        cold = self._plan(path,values)
        self.assertEqual(self._project(cold),warm)
        self.assertEqual(path.read_bytes(),committed)

    def test_already_viewed_letter_read_succeeds_without_ledger_write(self):
        values = {30017: {'letter_list': [{'id': 1000, 'is_viewed': True}]}}
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / 'already-viewed.json'
        plan = self._plan(path, values)
        connection = self._connection(plan)
        before = path.read_bytes()
        for _ in range(2):
            response, frames = self._send(connection, 30018, {'id': 1000})
            self.assertEqual(response, {'result': 0})
            self.assertEqual([frame.command for frame in frames], [30019])
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(connection._state, 'initialized')
        response, frames = self._send(connection, 30018, {'id': 999})
        self.assertEqual(response, {'result': 2})
        self.assertEqual([frame.command for frame in frames], [30019])
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(connection._state, 'initialized')
        self.assertEqual(plan._settings_store.snapshot()['role_transactions'], [])
        _state, overlays = self._project(plan)
        self.assertNotIn(30017, overlays)
        self.assertTrue(values[30017]['letter_list'][0]['is_viewed'])
        plan._settings_store.close()
        cold = self._plan(path, values)
        _cold_state, cold_overlays = self._project(cold)
        self.assertNotIn(30017, cold_overlays)
        self.assertTrue(values[30017]['letter_list'][0]['is_viewed'])


if __name__ == '__main__':
    unittest.main()
