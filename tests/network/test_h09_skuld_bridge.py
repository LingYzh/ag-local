from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import unittest

from v5_server.business import h08_item_grant_rules as item_rules
from v5_server.business import h08_item_grants as grants
from v5_server.business import h09_skuld_adapter as adapter
from v5_server.business import h09_skuld_shared_progress as shared


class SkuldBridgeRulesTests(unittest.TestCase):
    def test_initialization_reads_actual_wallet_after_an_unrelated_grant(self):
        from types import SimpleNamespace
        from v5_server.business import h09_skuld_projector as mode
        save_id = '12345678-1234-4123-8123-123456789abc'
        values = {0: {'fresh_policy_version': 10},
                  -69: {'version': 1, 'save_id': save_id, 'receipt_nodes': [], 'receipt_points': []},
                  15009: {'currency_list': [{'id': 76, 'num': 0}]},
                  17009: {'material_list': []}, 24043: {'plot_list': [123]}}
        projector = mode.Projector(values)
        tx = mode.make_intent(projector, 'mark', {'key': 1}, 100, {}, values, {}, {})
        projector.apply(tx, {}, values, {}, {})
        original = deepcopy(vars(projector))
        seed_before = deepcopy(values)
        store = SimpleNamespace(save_id=save_id, receipts_by_key=lambda keys: {})
        runtime = SimpleNamespace(store=store, role_state={'gear_projectors': {mode.REPLAY_KEY: projector}})
        plan = SimpleNamespace(_sqlite_runtime=runtime,
            _role_replay_values=lambda settings, now: dict(values),
            _daily_sign_snapshot=lambda now, settings: (None, None, {76: 100}, {76: 15009}))
        notes = adapter.initialization_notifications(plan, {}, 101)
        by_command = {command: body for command, _message, body in notes}
        self.assertEqual(by_command[24051]['point'], 100)
        self.assertEqual(by_command[24051]['client_opt'], [1])
        self.assertEqual(by_command[24043]['plot_list'], [123, 42010101])
        self.assertEqual(vars(projector), original)
        self.assertEqual(values, seed_before)

    def test_story_callback_can_publish_without_a_combat_report(self):
        from v5_server.business.h08_battle_session import BattleSessions, MAX_SESSION_SECONDS
        instant = [1]
        owner = object()
        sessions = BattleSessions(lambda current: current is owner,
                                  clock=lambda: instant[0], id_factory=lambda: 12345)
        session = sessions.issue(owner, 1, stage_id=5240101, mode='skuld_story',
                                 selection_snapshot={}, wire_dest=1001)
        instant[0] += MAX_SESSION_SECONDS + 1
        self.assertIs(sessions.owned(owner, 12345), session)
        self.assertIsNone(session.report)
        response = ((54033, 'p54_pb.sc_54033', {'result': 0}),)
        sessions.mark_settled(session, response)
        self.assertTrue(session.settled)
        self.assertEqual(session.response, response)

    def test_type10_task_gift_uses_the_pinned_native_material_route(self):
        from tools.research.current_config_tables import plain, read_constant_return
        path = Path(__file__).resolve().parents[2] / 'qa/h07/current-passport-contract-20261021-a/ItemCfg.lua.bytes'
        raw = path.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), item_rules.SOURCE_SHA256['ItemCfg.lua.bytes'])
        native = plain(read_constant_return('ItemCfg.lua', raw))['30015']
        row = item_rules.ITEM_RULES[30015]
        for name in ('id', 'type', 'sub_type', 'limit', 'use'):
            self.assertEqual(row[name], native[name])
        self.assertEqual(native['param'], [320])
        self.assertEqual(row['param'], {'1': 320})
        self.assertFalse(row['time_configured'])
        self.assertEqual(grants.wallet_provider(30015), 17009)
        own, values = {}, {17009: {'material_list': [{'id': 30015, 'num': 2}]}}
        before = deepcopy(values)
        result = grants.grant_rewards(own, values, [{'id': 30015, 'num': 5}], 100)
        self.assertEqual(result.wallet_rewards, {30015: 5})
        self.assertEqual(result.wallet_sources, {30015: 17009})
        self.assertEqual(result.provider_updates, {})
        self.assertEqual(result.own, own)
        self.assertEqual(values, before)

    def test_resident_overlay_never_reopens_the_shared_historical_parent(self):
        parent = {'activity_id': 321001, 'start_time': 1, 'stop_time': 500,
                  'state': 0, 'theme': 32, 'template': 100,
                  'sub_activity_id_list': [321201, 323641]}
        other = {'activity_id': 999, 'state': 7, 'opaque': ['preserve']}
        provider = {'activity_list': [parent, other]}
        before = deepcopy(provider)
        result = adapter.activity_overlay(provider, 100)
        rows = {row['activity_id']: row for row in result['activity_list']}
        self.assertEqual(rows[321001], parent)
        self.assertEqual(rows[999], other)
        self.assertEqual(rows[321201]['state'], 1)
        self.assertEqual(rows[321201]['sub_activity_id_list'], [320041])
        self.assertEqual(rows[320041]['sub_activity_id_list'], [320042, 320043, 320044, 320045])
        self.assertTrue(all(rows[ident]['state'] == 0 for ident in range(320041, 320046)))
        self.assertFalse(shared.limited_context(result, 100))
        self.assertEqual(provider, before)


if __name__ == '__main__':
    unittest.main()
