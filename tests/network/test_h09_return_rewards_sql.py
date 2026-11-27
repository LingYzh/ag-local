"""Observe an actual offline interval through authenticated SQLite logins."""
import unittest
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h08_return_rewards as comeback
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_confirmed_effects import verify_reconstruction
from v5_server.business.h09_sqlite_store import StoreError


class ReturnRewardsSqlTests(unittest.TestCase):
    def test_recommendation_rows_keep_packet_order_and_expire_once(self):
        now = 1_800_000_000
        tasks = {ident: dict(id=ident, progress=1, complete_flag=0, expired_timestamp=expiry)
                 for ident, expiry in ((60545, now+1), (60546, now), (60547, 0))}
        first = [{'id': 80}, {'id': 60545}, {'id': 60546}]
        last = [{'id': 60545}, {'id': 81}]
        comeback.render_recommendation_tasks(tasks, [first], last, now)
        self.assertEqual(first, [{'id': 80}, tasks[60545]])
        self.assertEqual(last, [{'id': 81}, tasks[60547]])
        self.assertIsNot(first[1], tasks[60545])

    def test_undated_progress_is_preserved_only_for_matching_captured_window(self):
        from copy import deepcopy
        now = 1_800_000_000
        end = now + comeback.DURATION
        source = {60401: dict(id=60401, progress=499, complete_flag=0, expired_timestamp=0)}
        for preserve, expected in ((True, 499), (False, 0)):
            tasks = deepcopy(source)
            intent = comeback._tx(comeback.ADMIT,60401,now,{'window_end':end,'preserve_source':preserve},[])
            comeback.validate_intent(intent)
            comeback.observe_task(tasks, intent)
            self.assertEqual((tasks[60401]['progress'], tasks[60401]['expired_timestamp']), (expected,end))
            comeback.observe_points(tasks, [{'id':22,'num':100}, {'id':35,'num':75}], now)
            self.assertEqual(tasks[60401]['progress'], min(500,expected+75))
            before = deepcopy(tasks)
            comeback.observe_task(tasks,intent)
            comeback.observe_points(tasks,[{'id':35,'num':95}],end)
            self.assertEqual(tasks,before)

    def test_legacy_open_replays_without_a_new_popup(self):
        now = 1_800_000_000
        from datetime import date, timedelta
        previous = (date.fromisoformat(comeback.logical_day(now)) - timedelta(days=14)).isoformat()
        tx = comeback.login_intent(None,previous,now)
        del tx['request']['show_picture']
        trial,_,_,_ = comeback.Projector({}).preview(tx,{}, {12009:{'user_level':50}})
        self.assertFalse(trial._provider['pic_sign'])
        self.assertEqual(tx['target_id'], 3001)
        self.assertEqual(comeback.login_provider(trial._provider, now)['return_vs_id'], 12)
        self.assertEqual(trial._provider['return_vs_id'], 3001)

    def test_actual_return_and_daily_claims_fault_and_cold(self):
        fx = _borrow_policy10_fixture(self)
        def provider():
            frames = [f for f in fx.init_frames if f.command == 62011]
            self.assertLessEqual(len(frames), 1)
            return (fx.plan._codec.decode('p62_pb.sc_62011', frames[0].body) if frames else None)
        def receipts():
            return fx.plan._sqlite_runtime.store._conn.execute(
                "select receipt_key from claim_receipts where family in ('return_sign_claim','return_resource_retrieve') order by receipt_key"
            ).fetchall()
        self.assertIsNone(provider())
        self.assertNotEqual(fx.call(62020, {})[0]['result'], 0)
        self.assertNotEqual(fx.call(62012, {'index': 1})[0]['result'], 0)
        fx.auth.NOW += 13 * comeback.DAY
        fx.cold()
        self.assertIsNone(provider())
        fx.auth.NOW += 14 * comeback.DAY
        fx.cold()
        start = provider()
        self.assertIsNotNone(start)
        self.assertEqual(start['return_vs_id'], 12)
        self.assertTrue(start['pic_sign'])
        self.assertEqual(fx.call(62020, {})[0], {'result': 0})
        revision = fx.plan._sqlite_runtime.store.revision
        self.assertEqual(fx.call(62020, {})[0], {'result': 0})
        fx.cold()
        self.assertEqual(fx.plan._sqlite_runtime.store.revision, revision)
        self.assertFalse(provider()['pic_sign'])
        self.assertEqual((start['receive_sign_index'], start['find_time']), (1, 1))
        self.assertNotEqual(fx.call(62012, {'index': 2})[0]['result'], 0)
        self.assertEqual(fx.call(62012, {'index': 1})[0], {'result': 0, 'item_list':[{'id':38,'num':1}]})
        self.assertNotEqual(fx.call(62012, {'index': 1})[0]['result'], 0)
        store = fx.plan._sqlite_runtime.store
        before, owned = store.revision, fx._wallet_balances()
        with patch.object(store, 'commit', side_effect=StoreError('injected')):
            with self.assertRaises(InitializationError):
                fx.call(62016, {})
        self.assertEqual(store.revision, before)
        fx.cold()
        self.assertEqual(provider()['received_sign_list'], [23001])
        self.assertEqual(fx._wallet_balances(), owned)
        grant = fx.call(62016, {})[0]
        self.assertEqual(grant['result'], 0)
        self.assertEqual(grant['item_list'], comeback._items(comeback.RETRIEVE, 3001, start['return_level']))
        self.assertNotEqual(fx.call(62016, {})[0]['result'], 0)
        fx.auth.NOW += comeback.DAY
        fx.cold()
        self.assertEqual((provider()['receive_sign_index'],provider()['find_time']), (1,0))
        self.assertEqual(fx.call(62012, {'index': 2})[0]['result'], 0)
        fx.cold()
        self.assertEqual(provider()['received_sign_list'], [23001,23002])
        self.assertEqual(provider()['return_vs_id'], 12)
        self.assertEqual(len(receipts()), 3)
        verify_reconstruction(fx.plan._sqlite_runtime.store)
