"""Native activity navigation, manual two-stage clear and activity wallet on SQLite."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h09_pt_scroll as mode, h09_pt_scroll_rules as rules
from v5_server.business import h08_item_use as timed
from v5_server.business.h08_battle_session import BattleSessions
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_wire import AppFrame
from v5_server.network.framing import ClientFrame
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.business.h07_initialization import InitializationError

class PtScrollSqlTests(TestCase):
    def setUp(self):
        self.fx = _borrow_policy10_fixture(self)
        self.aid = rules.LOCAL_ACTIVITY_ID
        self.dest = next(int(k) for k,v in rules.CATALOG[self.aid]['stages'].items() if v['mode']==1)
        self.fx.plan._battle_sessions = BattleSessions(lambda owner: owner is self.fx.game)
        self.fx.plan._battle_udp_port = 32100
        self.endpoint = BattleEndpoint(self.fx.plan._battle_sessions)

    def _hero(self):
        values = self.fx.plan._role_replay_values(
            self.fx.plan._settings_store.snapshot(), self.fx.plan._now(),
        )
        return next(row["hero_base_info"]["id"] for row in values[14009]["hero_info_list"]
                    if row.get("unlock") == 1)

    def _common(self):
        return {"type": 61, "dest": self.dest, "activity_id": self.aid,
            "battle_times": 1, "index": 0, "battle_vs": 305, "opts": [],
            "cooperate_unique_skill_id": 0, "cooperate_unique_skill_level": 1,
            "hero_list": [{"hero_id": self._hero(), "hero_type": 1,
                "owner_id": self.fx.game._base._broker._config.user_id}],
            "mimir_info": [{"mimir_id": 0, "hero_id": 0}]}

    def _call(self, command, request):
        self.fx.index += 1
        package = command // 1000
        body = self.fx.plan._codec.encode(f"p{package}_pb.cs_{command}", request)
        frame = ClientFrame(command, self.fx.index,
            self.fx.game._highest_server_index, body, 8)
        frames = self.fx.handle(frame)
        self.fx.game.responses_sent(frames)
        reply = next(row for row in frames if row.command == command + 1)
        return self.fx.plan._codec.decode(f"p{package}_pb.sc_{command + 1}", reply.body), frames

    @staticmethod
    def _varint(value):
        out = bytearray()
        while value >= 128:
            out.append((value & 127) | 128); value >>= 7
        out.append(value)
        return bytes(out)

    @classmethod
    def _vf(cls, field, value): return cls._varint(field << 3) + cls._varint(value)
    @classmethod
    def _bf(cls, field, value): return cls._varint((field << 3) | 2) + cls._varint(len(value)) + value

    def _udp_report(self, session, outcome):
        key, peer = ("pt-scroll", session.battle_id), SimpleNamespace(ready=False)
        ready = self._vf(1, session.player_id) + self._vf(2, session.battle_id)
        self.endpoint._application(key, peer, AppFrame(1, 130, ready, rpc_id=1))
        nested = self._vf(2, 120000) + self._bf(14, self._varint(80))
        nested += self._bf(15, self._varint(1)) + self._vf(11, 0)
        body = (self._vf(1, session.battle_id) + self._vf(2, session.player_id)
                + self._vf(3, outcome) + self._bf(4, nested))
        replies = self.endpoint._application(key, peer, AppFrame(1, 132, body, rpc_id=2))
        self.assertTrue(any(row.opcode == 134 for row in replies))

    def _enter(self):
        response, frames = self._call(54030, {
            "common_info": self._common(), "is_restarted_battle": 0})
        self.assertEqual(response["result"], 0)
        self.assertTrue({54031, 54003, 54007} <= {row.command for row in frames})
        return self.fx.plan._battle_sessions.current()

    def _pt_provider(self):
        projectors = self.fx.plan._sqlite_runtime.role_state.get("gear_projectors", {})
        return projectors[mode.REPLAY_KEY]._provider["activities"][str(self.aid)]

    def _balance(self, item_id):
        settings = self.fx.plan._settings_store.snapshot()
        _day, _signed, balances, _sources = self.fx.plan._daily_sign_snapshot(
            self.fx.plan._now(), settings, include_role_transactions=False,
        )
        return balances.get(item_id, 0)

    def _timed_count(self, item_id):
        projector = self.fx.plan._sqlite_runtime.role_state["gear_projectors"]["timed_item_use"]
        return sum(row["count"] for row in projector.private_response_dto()["timed_batches"].values()
                   if row["item_id"] == item_id and row["expires"] > self.fx.plan._now())

    def _win_one(self):
        session = self._enter()
        self._udp_report(session, 1)
        result, _ = self._call(54032, {"battle_id": session.battle_id})
        self.assertEqual(result["result"], 0)
        return result


    def test_two_normal_clears_ticket_claim_final_stage_and_cold(self):
        frames = self.fx.init_frames
        out = [self.fx.plan._codec.decode('p76_pb.sc_76151',f.body) for f in frames if f.command==76151]
        self.assertEqual(sum(r['activity_id'] == self.aid for r in out), 1)
        tasks = [r for f in frames if f.command==28001 for r in self.fx.plan._codec.decode('p28_pb.sc_28001',f.body)['assignment_list']]
        daily = next(i for i,v in rules.TASKS_BY_ACTIVITY[rules.CATALOG[self.aid]['task_activity_id']].items() if v['condition']==1)
        self.assertEqual([r['progress'] for r in tasks if r['id']==daily],[1])
        self.assertEqual(self._call(76152,{'activity_id':self.aid,'up_select':rules.rotation(self.aid,self.fx.plan._now())['suits'][-1]})[0]['result'],0)
        session = self._enter()
        self._udp_report(session,3)
        rev=self.fx.plan._sqlite_runtime.store.revision
        self.assertEqual(self._call(54032,{'battle_id':session.battle_id})[0]['battle_result']['result'],3)
        self.assertEqual(self.fx.plan._sqlite_runtime.store.revision,rev)
        self._win_one()
        winning=self._win_one()
        self.assertEqual(self._call(54032,{'battle_id':winning['battle_result']['battle_id']})[0],winning)
        self.assertEqual(self._pt_provider()['clear_times'],2)
        req={'activity_id':self.aid,'times':1,'assignment_id_list':[daily]}
        claimed,claim_frames=self._call(76154,req)
        self.assertEqual(claimed['result'],0)
        self.assertTrue({28007, 76151, 17023, 76155} <= {r.command for r in claim_frames})
        self.assertNotEqual(self._call(76154,req)[0]['result'],0)

        self.dest=next(int(k) for k,v in rules.CATALOG[self.aid]['stages'].items() if v['mode']==2)
        item,cost=rules.CATALOG[self.aid]['stages'][str(self.dest)]['cost']
        before=self._timed_count(item)
        result=self._win_one()
        self.assertEqual(self._timed_count(item),before-cost)
        self.fx.cold()
        self.assertIn(rules.CATALOG[self.aid]['stages'][str(self.dest)]['stage_id'],self._pt_provider()['clear_stage_list'])
        self.assertEqual(self._timed_count(item),before-cost)
        self.assertNotEqual(self._call(76154,req)[0]['result'],0)

    def test_sweep_requires_manual_clear_and_repeat_grants_unique_equipment(self):
        common = self._common()
        request = {'common_info': common, 'chapter_id': self.aid}
        self.assertNotEqual(self._call(54038, request)[0]['result'], 0)
        self._win_one()
        common['battle_times'] = 3
        result, frames = self._call(54038, request)
        self.assertEqual((result['result'], result['battle_result']['battle_id']), (0, 0))
        self.assertIn('player_info', result)
        self.assertEqual(len(result['battle_result']['all_drop_list']), 3)
        self.assertIn(76151, {f.command for f in frames})
        self.assertEqual(self._pt_provider()['clear_times'], 4)
        tickets = {'activity_id': self.aid, 'times': 2, 'assignment_id_list': []}
        self.assertEqual(self._call(76154, tickets)[0]['result'], 0)
        self.dest = next(int(k) for k,v in rules.CATALOG[self.aid]['stages'].items() if v['mode'] == 2)
        common = self._common()
        request = {'common_info': common, 'chapter_id': self.aid}
        suit = rules.rotation(self.aid, self.fx.auth.NOW)['suits'][-1]
        self.assertEqual(self._call(76152, {'activity_id': self.aid, 'up_select': suit})[0]['result'], 0)
        result = self._win_one()
        self.assertTrue(any(r['id'] % 10000 == suit for g in result['battle_result']['all_drop_list'] for r in g['gain_list']))
        store = self.fx.plan._sqlite_runtime.store
        first = store.index_map('role-instance-highwater').get('equipment')
        result, frames = self._call(54038, request)
        self.assertEqual(result['result'], 0)
        granted = [r for f in frames if f.command == 17023 for r in
                   self.fx.plan._codec.decode('p17_pb.sc_17023', f.body).get('equip_list', [])]
        self.assertEqual([r['equip_id'] for r in granted], [first + 1])
        self.assertEqual(granted[0]['prefab_id'] % 10000, suit)
        self.fx.cold()
        self.assertEqual(self.fx.plan._sqlite_runtime.store.index_map('role-instance-highwater').get('equipment'), first + 1)
        self.assertNotEqual(self._call(54038, request)[0]['result'], 0)

    def test_failed_claim_retry_daily_reset_and_month_rollover(self):
        tasks = rules.TASKS_BY_ACTIVITY[rules.CATALOG[self.aid]['task_activity_id']]
        daily = next(i for i,v in tasks.items() if v['condition']==1)
        request = {'activity_id': self.aid, 'times': 0, 'assignment_id_list': [daily]}
        store = self.fx.plan._sqlite_runtime.store
        revision = store.revision
        with patch.object(store, 'commit', side_effect=StoreError('pt-claim-write')):
            with self.assertRaises(InitializationError):
                self._call(76154, request)
        self.assertEqual(store.revision, revision)
        self.fx.cold()
        self.assertNotIn(daily, self._pt_provider()['claimed_task_ids'])
        self.assertEqual(self._call(76154, request)[0]['result'], 0)
        self.fx.cold()
        self.assertNotEqual(self._call(76154, request)[0]['result'], 0)
        self.fx.auth.NOW += 86400
        self.fx.cold()
        self.assertEqual(self._call(76154, request)[0]['result'], 0)
        end = self._pt_provider()['window_end']
        self.fx.auth.NOW = end
        self.fx.cold()
        self.assertGreater(self._pt_provider()['window_end'], end)
        self.assertEqual(self._pt_provider()['clear_times'], 0)
        self.assertEqual(self._call(76154, request)[0]['result'], 0)
