"""Synthetic full-plan replay of split 58018 claims and rich 58002 detail."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT),str(ROOT/'tests/network')]
import test_h07_gear_rpc as gear_support
from test_h07_task_reward_rpc import _values as base_values
import test_h08_backhome_details as home_support
from test_h08_canteen_claim import FIXTURE
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import OwnAccountPlan
from v5_server.business import h08_canteen_claim as canteen
from v5_server.network.codec import Codec


class CanteenFullPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec((ROOT/'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(),SCHEMA_SHA256)

    def fixture_home(self):
        home = home_support._home(self.codec)
        home['ingredients'] = deepcopy(FIXTURE['initial_ingredients'])
        home['backhome_hero'] = []
        for hero in FIXTURE['heroes']:
            row = home_support._minimum_message(self.codec,'p58_pb.backhome_hero_net_rec')
            row.update(hero)
            home['backhome_hero'].append(row)
        entries = []
        for task in FIXTURE['tasks']:
            row = home_support._minimum_message(self.codec,'p58_pb.entrust_net_rec')
            row.update(task,duration=FIXTURE['duration'],start_time=FIXTURE['start_time'])
            entries.append(row)
        home['canteens'][0]['entrust'] = entries
        return home

    def real_plan(self, path, values, catalog):
        for hero in values[14009]['hero_info_list']:
            if hero.get('unlock') == 1 and not hero['hero_base_info'].get('level'):
                hero['hero_base_info']['level'] = 1
        fixture = gear_support.GearAtomicRpcTests._plan(self,path,values)
        plan = OwnAccountPlan.__new__(OwnAccountPlan)
        plan.__dict__.update(fixture.__dict__)
        plan._seed['format_version'] = 5
        plan._provider_records = plan._seed['records']
        plan._content = {'clock':{'timezone_offset_minutes':480,'daily_refresh_hour':5},'starter':{'skin_id':1}}
        plan._clock = lambda: FIXTURE['claim_timestamp']
        plan._daily_sign_enabled = True
        plan._continuous_rewards_enabled = False
        plan._daily_sign_seed_day = plan._logical_daily_sign_day(FIXTURE['claim_timestamp'])
        plan._daily_sign_seed_days = frozenset()
        plan._navigation_catalog = SimpleNamespace(backhome_details=catalog)
        plan._items = [(r['command'], 'clock' if r['command'] in (10503,10201) else 'snapshot',
                        'p%d_pb.sc_%d' % (r['command']//1000,r['command']))
                       for r in plan._seed['records']]
        return plan

    def test_split_claims_wallet_58002_and_cold_replay(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = self.fixture_home()
        catalog = home_support._catalog(self.codec,current_home=home)
        values = base_values()
        values[10503]['timestamp'] = FIXTURE['claim_timestamp'] - 100000
        values[58001] = home
        values[15009] = {'currency_list':[{'id':2,'num':10000}]}
        values[17009] = {'material_list':[{'id':41701,'num':FIXTURE['initial_41701']},{'id':41201,'num':40}]}
        path = Path(temp.name)/'settings.json'
        plan = self.real_plan(path,values,catalog)
        before = {r['command']:deepcopy(v) for r,v in zip(plan._seed['records'],plan._provider_values(plan._now()),strict=True)}
        connection = gear_support.GearAtomicRpcTests._connection(self,plan)
        seed_values = [FIXTURE['synthetic_seeds'][str(i)] for i in (1,2,3,4)]
        for positions, seeds in (((1,2),seed_values[:2]),((3,4),seed_values[2:])):
            with patch.object(canteen.secrets,'randbits',side_effect=seeds):
                result, frames = gear_support.GearAtomicRpcTests._send(
                    self,connection,58018,{'architecture_id':4,'pos':list(positions)})
            self.assertEqual(result['result'],0)
            self.assertEqual([f.command for f in frames],[17023,17023,58019])
            for frame, pos in zip(frames,positions):
                wire = self.codec.decode('p17_pb.sc_17023',frame.body)
                expected = FIXTURE['expected_notification_wallets'][str(pos)]
                self.assertEqual({r['id']:r['num'] for r in wire.get('back_home_list',[])},
                                 {int(k):v for k,v in expected['ingredients'].items()})
                self.assertEqual({r['id']:r['num'] for r in wire.get('normal_items',[])},
                                 {41701:expected['41701']})
        repeated, _ = gear_support.GearAtomicRpcTests._send(self,connection,58018,{'architecture_id':4,'pos':[1]})
        self.assertEqual(repeated['result'],2)
        result, frames = gear_support.GearAtomicRpcTests._send(self,connection,58002,{'nothing':1})
        self.assertEqual(result['result'],0)
        rich = result
        self.assertTrue(all(row.get('hero_list',[]) == [] and row['start_time'] == 0 for row in rich['canteens'][0]['entrust']))
        self.assertEqual(rich['furnitures'],home['furnitures'])
        expected_ingredients = {r['id']:r['num'] for r in FIXTURE['initial_ingredients']}
        for pos in (1,2,3,4):
            expected_ingredients.update({int(k):v for k,v in FIXTURE['expected_notification_wallets'][str(pos)]['ingredients'].items()})
        self.assertEqual({r['id']:r['num'] for r in rich['ingredients']},expected_ingredients)
        current = {r['command']:v for r,v in zip(plan._seed['records'],plan._provider_values(plan._now()),strict=True)}
        self.assertEqual(next(r['num'] for r in current[17009]['material_list'] if r['id']==41701),FIXTURE['expected_notification_wallets']['4']['41701'])
        self.assertEqual(current[14009],before[14009])
        self.assertEqual(current[58001]['furnitures'],before[58001]['furnitures'])
        self.assertEqual(rich['dorms'],catalog.render(home)['dorms'])
        cold_expected = deepcopy(rich)
        ledger = plan._settings_store.snapshot()['role_transactions']
        self.assertEqual(len(ledger),2)
        plan.close()
        cold = self.real_plan(path,values,catalog)
        connection = gear_support.GearAtomicRpcTests._connection(self,cold)
        reopened, _ = gear_support.GearAtomicRpcTests._send(self,connection,58002,{'nothing':1})
        self.assertEqual(reopened,cold_expected)
        self.assertEqual(cold._settings_store.snapshot()['role_transactions'],ledger)
        self.assertEqual(cold._seed['records'],plan._seed['records'])
        cold.close()

    def test_unrecognized_ingredient_cannot_be_added_as_furniture(self):
        from v5_server.business.h07_gear_rpc import preview_values_with_balances
        home = self.fixture_home()
        with self.assertRaises(ValueError):
            preview_values_with_balances({58001:home},{51001:5},{51001:58001})
        self.assertFalse(any(x['furniture_id'] == 51001 for x in home['furnitures']))

    def test_dispatch_cancel_cold_codec_and_cas(self):
        from v5_server.business.h07_settings_store import SettingsStoreError
        from v5_server.network.framing import ClientFrame
        from v5_server.business.h07_account_snapshot import InitializationError
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = self.fixture_home()
        home['canteens'][0]['careers'] = []
        for dorm in home['dorm']:
            dorm['archives_id'] = []
        task = home['canteens'][0]['entrust'][3]
        task.update(hero_list=[], start_time=0)
        hero = home_support._minimum_message(self.codec, 'p58_pb.backhome_hero_net_rec')
        hero.update(hero_id=1095, archives_id=1095, fatigue=140)
        home['backhome_hero'].append(hero)
        catalog = home_support._catalog(self.codec, current_home=home)
        values = base_values()
        values[10503]['timestamp'] = FIXTURE['claim_timestamp'] - 100000
        values[58001] = home
        values[58169] = {'hero_pos_list': []}
        values[15009] = {'currency_list': [{'id': 2, 'num': 10000}]}
        values[17009] = {'material_list': [{'id': 41701, 'num': FIXTURE['initial_41701']}, {'id': 41201, 'num': 40}]}
        path = Path(temp.name) / 'settings.json'
        plan = self.real_plan(path, values, catalog)
        connection = gear_support.GearAtomicRpcTests._connection(self, plan)
        send = lambda request: gear_support.GearAtomicRpcTests._send(self, connection, 58102, request)
        lock, _ = gear_support.GearAtomicRpcTests._send(self, connection, 58218, {'hero_id': 1095, 'type': 1})
        self.assertEqual(lock['result'], 0)
        request = {'architecture_id': 4, 'pos': 4, 'hero_list': [1095], 'duration': 480}
        result, frames = send(request)
        self.assertEqual(result, {'result': 0})
        self.assertEqual([f.command for f in frames], [58027, 58103])
        self.assertEqual(connection.events[-1].command, 58102)
        self.assertEqual(connection.events[-1].code, 'canteen_task_dispatched')
        self.assertEqual(plan._settings_store.snapshot()['role_transactions'][-1]['kind'],
                         'canteen_task_dispatch_v2')
        fatigue = self.codec.decode('p58_pb.sc_58027', frames[0].body)['fatigue_list']
        self.assertEqual(next(h['fatigue'] for h in fatigue if h['archives_id'] == 1095), 20)
        previous = connection._last_request_index
        duplicate = ClientFrame(58102, previous, connection._highest_server_index,
            self.codec.encode('p58_pb.cs_58102', request), 8)
        with self.assertRaises(InitializationError):
            connection._handle_extension_rpc(duplicate)
        # An old index must not append another transaction.
        self.assertEqual(len(plan._settings_store.snapshot()['role_transactions']), 2)
        plan.close()

        plan = self.real_plan(path, values, catalog)
        connection = gear_support.GearAtomicRpcTests._connection(self, plan)
        overlays = {}
        plan._role_projection(plan._now(), plan._settings_store.snapshot(), plan._base_balances,
                              plan._base_sources, provider_overlays=overlays)
        restored = next(h for h in overlays[58001]['backhome_hero'] if h['hero_id'] == 1095)
        self.assertEqual((restored['is_lock'], restored['fatigue']), (1, 20))
        with patch.object(plan._settings_store, 'commit_role_transaction',
                          side_effect=SettingsStoreError('settings-store-role-revision-conflict')):
            response, frames = send({'architecture_id': 4, 'pos': 4})
        self.assertEqual(response, {'result': 2})
        self.assertEqual([f.command for f in frames], [58103])
        response, frames = send({'architecture_id': 4, 'pos': 4})
        self.assertEqual(response, {'result': 0})
        self.assertEqual([f.command for f in frames], [58027, 58103])
        self.assertEqual(connection.events[-1].command, 58102)
        self.assertEqual(connection.events[-1].code, 'canteen_task_cancelled')
        self.assertEqual(plan._settings_store.snapshot()['role_transactions'][-1]['kind'],
                         'canteen_task_cancel')
        fatigue = self.codec.decode('p58_pb.sc_58027', frames[0].body)['fatigue_list']
        self.assertEqual(next(h['fatigue'] for h in fatigue if h['archives_id'] == 1095), 140)
        committed = path.read_bytes()
        self.assertEqual(send({'architecture_id': 4, 'pos': 4})[0], {'result': 2})
        self.assertEqual(path.read_bytes(), committed)
        self.assertEqual(send(request)[0], {'result': 0})
        plan._clock = lambda: FIXTURE['claim_timestamp'] + 480 * 60
        with patch.object(canteen.secrets, 'randbits', return_value=7):
            response, frames = gear_support.GearAtomicRpcTests._send(
                self, connection, 58018, {'architecture_id': 4, 'pos': [4]})
        self.assertEqual(response['result'], 0)
        self.assertEqual([f.command for f in frames], [17023, 58019])
        state = plan._settings_store.snapshot()
        self.assertEqual([t['kind'] for t in state['role_transactions']], [
            'dorm_hero_lock', 'canteen_task_dispatch_v2', 'canteen_task_cancel',
            'canteen_task_dispatch_v2', 'canteen_task_claim'])
        plan.close()
        plan = self.real_plan(path, values, catalog)
        plan._clock = lambda: FIXTURE['claim_timestamp'] + 480 * 60
        overlays = {}
        plan._role_projection(plan._now(), plan._settings_store.snapshot(), plan._base_balances,
                              plan._base_sources, provider_overlays=overlays)
        restored = next(h for h in overlays[58001]['backhome_hero'] if h['hero_id'] == 1095)
        slot = next(t for t in overlays[58001]['canteens'][0]['entrust'] if t['pos'] == 4)
        self.assertEqual((restored['is_lock'], restored['fatigue'], slot['start_time'], slot['hero_list']),
                         (1, 20, 0, []))
        self.assertEqual(plan._settings_store.snapshot(), state)
        plan.close()

    def test_batch_codec_atomic_cas_and_cold(self):
        from v5_server.business.h07_settings_store import SettingsStoreError
        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.network.framing import ClientFrame
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = self.fixture_home()
        home['canteens'][0]['careers'] = []
        for dorm in home['dorm']:
            dorm['archives_id'] = []
        for slot in home['canteens'][0]['entrust']:
            if slot['pos'] in (1, 4):
                slot.update(hero_list=[], start_time=0)
        for hid in (1095, 1060):
            row = home_support._minimum_message(self.codec, 'p58_pb.backhome_hero_net_rec')
            row.update(hero_id=hid, archives_id=hid, fatigue=140)
            home['backhome_hero'].append(row)
        catalog = home_support._catalog(self.codec, current_home=home)
        values = base_values()
        own = deepcopy(values[14009]['hero_info_list'][0])
        own['hero_base_info']['id'] = 1060
        values[14009]['hero_info_list'].append(own)
        values[10503]['timestamp'] = FIXTURE['claim_timestamp'] - 100000
        values[58001], values[58169] = home, {'hero_pos_list': []}
        values[15009] = {'currency_list': [{'id': 2, 'num': 10000}]}
        values[17009] = {'material_list': [{'id': 41701, 'num': FIXTURE['initial_41701']}, {'id': 41201, 'num': 40}]}
        path = Path(temp.name) / 'settings.json'
        plan = self.real_plan(path, values, catalog)
        connection = gear_support.GearAtomicRpcTests._connection(self, plan)
        send = lambda command, data: gear_support.GearAtomicRpcTests._send(self, connection, command, data)
        request = {'architecture_id': 4, 'entrust_list': [
            {'pos': 1, 'hero_list': [1095], 'duration': 480},
            {'pos': 4, 'hero_list': [1060], 'duration': 480}]}
        bad = deepcopy(request)
        bad['entrust_list'][1]['pos'] = 3
        original = path.read_bytes()
        response, frames = send(58100, bad)
        self.assertEqual(response, {'result': 2})
        self.assertEqual([f.command for f in frames], [58101])
        self.assertEqual(path.read_bytes(), original)
        with patch.object(plan._settings_store, 'commit_role_transaction',
                          side_effect=SettingsStoreError('settings-store-role-revision-conflict')):
            response, frames = send(58100, request)
        self.assertEqual(response, {'result': 2})
        self.assertEqual([f.command for f in frames], [58101])
        self.assertEqual(path.read_bytes(), original)
        response, frames = send(58100, request)
        self.assertEqual(response, {'result': 0})
        self.assertEqual([f.command for f in frames], [58027, 58101])
        self.assertEqual(connection.events[-1].code, 'canteen_tasks_dispatched')
        fatigue = self.codec.decode('p58_pb.sc_58027', frames[0].body)['fatigue_list']
        amounts = {h['archives_id']: h['fatigue'] for h in fatigue}
        self.assertEqual((amounts[1095], amounts[1060]), (20, 20))
        ledger = plan._settings_store.snapshot()['role_transactions']
        self.assertEqual(len(ledger), 1)
        self.assertEqual(ledger[0]['kind'], 'canteen_task_batch_dispatch_v2')
        previous = connection._last_request_index
        duplicate = ClientFrame(58100, previous, connection._highest_server_index,
            self.codec.encode('p58_pb.cs_58100', request), 8)
        with self.assertRaises(InitializationError):
            connection._handle_extension_rpc(duplicate)
        plan.close()
        plan = self.real_plan(path, values, catalog)
        connection = gear_support.GearAtomicRpcTests._connection(self, plan)
        self.assertEqual(send(58100, request)[0], {'result': 2})
        for pos in (1, 4):
            result, frames = send(58102, {'architecture_id': 4, 'pos': pos})
            self.assertEqual(result, {'result': 0})
            self.assertEqual([f.command for f in frames], [58027, 58103])
        overlays = {}
        plan._role_projection(plan._now(), plan._settings_store.snapshot(), plan._base_balances,
                              plan._base_sources, provider_overlays=overlays)
        fatigue = {h['hero_id']: h['fatigue'] for h in overlays[58001]['backhome_hero']}
        self.assertEqual((fatigue[1095], fatigue[1060]), (140, 140))
        plan.close()
