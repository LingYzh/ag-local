from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests/network')]
import test_h07_local_resources as fixtures
from v5_server.business import h07_local_resources as resources
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


class GoldPurchaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(fixtures._SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    @staticmethod
    def _values():
        values = fixtures._values(stamina=0)
        values[15009]['currency_list'] = [{'id':1,'num':10000}, {'id':2,'num':500}, {'id':4,'num':0}]
        return values

    @staticmethod
    def _transaction(kind, now):
        return {'kind':kind, 'target_id':2 if kind == 'gold_purchase' else 1,
                'items':[], 'timestamp':now}

    def _plan(self, values):
        return fixtures._ResourcePlan(self.codec, values,
            sources={1:15009,2:15009,4:15009,20001:17009})

    def test_all_ten_prices_and_eleventh_rejection_are_atomic(self):
        values = self._values()
        now = values[10503]['timestamp'] + 60
        projector = resources.ResourceProjector(values)
        balances, sources = {1:10000,2:500,4:0}, {1:15009,2:15009,4:15009}
        for n, cost in enumerate((10,20,30,40,50,50,50,50,50,100), 1):
            before = dict(balances)
            self.assertEqual(projector.apply(self._transaction('gold_purchase', now+n), balances, sources),
                             [{'id':2,'num':10000}])
            self.assertEqual(balances, {**before, 1:before[1]-cost, 2:before[2]+10000})
            self.assertEqual(projector.values()[15007], {'left_time_coin':n,'left_time_fatigue':0})
        original = (deepcopy(projector.__dict__), dict(balances), dict(sources))
        with self.assertRaises(ValueError):
            projector.apply(self._transaction('gold_purchase', now+20), balances, sources)
        self.assertEqual((projector.__dict__, balances, sources), original)

    def test_shared_stamina_counters_and_exact_daily_boundary(self):
        values = self._values()
        now = values[10503]['timestamp'] + 60
        projector = resources.ResourceProjector(values)
        balances, sources = {1:10000,2:500,4:0}, {1:15009,2:15009,4:15009}
        for n, kind in enumerate(('gold_purchase','stamina_purchase','gold_purchase'), 1):
            projector.apply(self._transaction(kind, now+n), balances, sources)
        self.assertEqual(projector.values()[15007], {'left_time_coin':2,'left_time_fatigue':1})
        self.assertEqual(balances, {1:9945,2:20500,4:60})
        self.assertEqual(projector.values()[12089]['total_buy_fatigue_times'], 1)
        projector.advance(fixtures._local_epoch(2026,10,20,4,59))
        self.assertEqual(projector.values()[15007], {'left_time_coin':2,'left_time_fatigue':1})
        projector.advance(fixtures._local_epoch(2026,10,20,5))
        self.assertEqual(projector.values()[15007], {'left_time_coin':0,'left_time_fatigue':0})
        self.assertEqual(projector.values()[12089]['total_buy_fatigue_times'], 1)

    def test_failure_preserves_metadata_and_wallet(self):
        for coins, gold, source in ((9,500,15009), (100,0xffffffff-9999,15009), (100,500,17009)):
            values = self._values()
            projector = resources.ResourceProjector(values)
            balances, sources = {1:coins,2:gold,4:0}, {1:15009,2:source,4:15009}
            original = (deepcopy(projector.__dict__), dict(balances), dict(sources))
            with self.assertRaises(ValueError):
                projector.apply(self._transaction('gold_purchase', values[10503]['timestamp']+60), balances, sources)
            self.assertEqual((projector.__dict__, balances, sources), original)

    def test_rpc_notifies_absolute_wallet_and_count_before_reward_reply(self):
        plan = self._plan(self._values())
        connection = fixtures._ResourceConnection(plan, self.codec)
        for n, cost_total in ((1,10), (2,30)):
            frame = ClientFrame(15012,n,0,self.codec.encode('p15_pb.cs_15012',{'id':2}),8)
            rows = resources.handle_resource_rpc(connection,frame)
            self.assertEqual([r.command for r in rows], [17023,15007,15013])
            self.assertEqual(self.codec.decode('p17_pb.sc_17023',rows[0].body)['normal_items'],
                [{'id':1,'num':10000-cost_total}, {'id':2,'num':500+10000*n}])
            self.assertEqual(self.codec.decode('p15_pb.sc_15007',rows[1].body),
                {'left_time_coin':n,'left_time_fatigue':0})
            self.assertEqual(self.codec.decode('p15_pb.sc_15013',rows[-1].body),
                {'result':0,'reward_list':[{'id':2,'num':10000}]})
        saved = plan._settings_store.snapshot()
        restarted = self._plan(self._values())
        restarted._settings_store.state = deepcopy(saved)
        initial = restarted._daily_sign_snapshot(restarted._now(), saved)[-2:]
        wallet = restarted._role_projection(restarted._now(), saved, *initial)[1]
        self.assertEqual((wallet[1],wallet[2]), (9970,20500))

    def test_rpc_other_currency_ids_do_not_write(self):
        plan = self._plan(self._values())
        original = plan._settings_store.snapshot()
        connection = fixtures._ResourceConnection(plan,self.codec)
        for n, currency_id in enumerate((0,1,3,0xffffffff),1):
            frame = ClientFrame(15012,n,0,self.codec.encode('p15_pb.cs_15012',{'id':currency_id}),8)
            rows = resources.handle_resource_rpc(connection,frame)
            self.assertEqual([r.command for r in rows],[15013])
            self.assertEqual(self.codec.decode('p15_pb.sc_15013',rows[-1].body),{'result':2})
            self.assertEqual(plan._settings_store.snapshot(),original)

    def test_missing_permanent_output_currency_uses_the_canonical_inventory_route(self):
        values = self._values()
        values[15009]['currency_list'] = [row for row in values[15009]['currency_list'] if row['id'] != 2]
        plan = self._plan(values)
        original = plan._settings_store.snapshot()
        connection = fixtures._ResourceConnection(plan,self.codec)
        frame = ClientFrame(15012,1,0,self.codec.encode('p15_pb.cs_15012',{'id':2}),8)
        rows = resources.handle_resource_rpc(connection,frame)
        self.assertEqual([row.command for row in rows],[17023,15007,15013])
        self.assertEqual(self.codec.decode('p15_pb.sc_15013',rows[-1].body),
                         {'result':0,'reward_list':[{'id':2,'num':10000}]})
        inventory = self.codec.decode('p17_pb.sc_17023',rows[0].body)
        self.assertIn({'id':2,'num':10000},inventory['normal_items'])
        self.assertEqual(plan._settings_store.snapshot()['revision'],original['revision']+1)


if __name__ == '__main__':
    unittest.main()
