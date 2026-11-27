from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import unittest

from v5_server.business import h09_osiris as engine
from v5_server.business import h09_osiris_adapter as adapter
from v5_server.business import h09_osiris_battle as battle
from v5_server.business.h08_battle_session import BattleSessionError
from v5_server.network.codec import Codec


class OsirisBridgeTests(unittest.TestCase):
    def test_formal_zero_wire_snapshots_are_captured_without_inventing_claims(self):
        from v5_server.business import h09_osiris_projector as mode
        from v5_server.business import h09_osiris_seed as seed
        values = {68171: {}, 60201: {'activity_id': 3639701, 'point': 100},
            seed.SEED_KEY: seed.metadata([{'command': 60201,
                                          'values': {'activity_id': 323801, 'point': 0}}]),
            -70: {'version': 1, 'save_id': '12345678-1234-4123-8123-123456789abc',
                  'receipt_points': [], 'limited_active': False}}
        before = deepcopy(values)
        projector = mode.Projector(values)
        state = projector.current(values, {}, {}, 100)
        self.assertEqual(state['origin'], 'captured')
        self.assertEqual(state['stages'], {})
        self.assertEqual(state['claimed_points'], [])
        with self.assertRaises(ValueError):
            engine.claim_points(state, [32380101], 101)
        self.assertEqual(values, before)

    def test_actual_lease_accepts_osiris_mode_report_with_zero_elapsed(self):
        from v5_server.business.h08_battle_session import BattleSessions
        from v5_server.network.battle_report import ModeReport
        owner, peer = object(), ('127.0.0.1', 12345)
        sessions = BattleSessions(lambda candidate: candidate is owner,
                                  clock=lambda: 100, id_factory=lambda: 12345)
        session = sessions.issue(owner, 123, stage_id=5260131, mode='osiris',
                                 selection_snapshot={}, wire_dest=5260131)
        self.assertTrue(sessions.ready(peer, 123, session.battle_id))
        report = ModeReport(session.battle_id, 123, 1, 0, (99,), (0,))
        self.assertIs(sessions.accept_report(peer, report), session)
        self.assertIs(session.report, report)
        sessions.mark_settled(session, ((54033, 'p54_pb.sc_54033', {'result': 0}),))
        self.assertTrue(session.settled)

    def test_projector_accepts_the_last_exact_bid_in_engine_range(self):
        from v5_server.business import h09_osiris_projector as mode
        values = {0: {'fresh_policy_version': 10}, -70: {
            'version': 1, 'save_id': '12345678-1234-4123-8123-123456789abc',
            'receipt_points': [], 'limited_active': False}}
        projector = mode.Projector(values)
        body = {'real_stage_id': 5260131, 'activity_id': 323801,
                'bid': engine.MAX_BID,
                'hero_refs': [{'hero_id': 102003, 'hero_type': 2}]}
        tx = mode.make_intent(projector, 'begin', body, 100, {}, values, {}, {})
        projector.apply(tx, {}, values, {}, {})
        self.assertEqual(projector._state['pending']['bid'], (1 << 52) - 1)

    def test_task_visibility_and_claim_gates_preserve_other_families(self):
        from v5_server.business import h09_osiris_shared_progress as shared
        activities = {'activity_list': []}
        rows = [{'id': 60505}, {'id': 150395}, {'task_id': 150396},
                {'id': 40108001}, {'id': 6001, 'arbitrary': [1]}]
        before = deepcopy(rows)
        visible = shared.visible_rows(rows, activities, 100)
        self.assertEqual(visible, [rows[0], rows[4]])
        visible[1]['arbitrary'].append(2)
        self.assertEqual(rows, before)
        self.assertTrue(shared.claimable(60505, activities, 100))
        self.assertFalse(shared.claimable(6001, activities, 100))
        for ident in (150395, 150396, 40108001):
            self.assertFalse(shared.claimable(ident, activities, 100))
        active = {'activity_list': [{'activity_id': 331001, 'state': 1,
                  'start_time': 100, 'stop_time': 200}]}
        self.assertEqual(shared.visible_rows(rows, active, 100), before)
        self.assertTrue(shared.claimable(150395, active, 199))
        self.assertFalse(shared.claimable(150395, active, 200))

    def setUp(self):
        self.state = engine.init('12345678-1234-4123-8123-123456789abc', 100, fresh=True)
        self.values = {14009: {'hero_info_list': [
            {'hero_base_info': {'id': 1084}, 'unlock': 1}]},
            12009: {'user_level': 30}}
        self.common = {'type': 86, 'activity_id': 323801, 'dest': 5260131,
            'battle_times': 1, 'index': 0, 'battle_vs': 305,
            'cooperate_unique_skill_id': 0, 'cooperate_unique_skill_level': 0,
            'opts': [], 'hero_list': [
                {'hero_id': 102003, 'hero_type': 2, 'owner_id': 0},
                {'hero_id': 108904, 'hero_type': 2, 'owner_id': 0},
                {'hero_id': 108408, 'hero_type': 2, 'owner_id': 0}]}

    def test_mixed_trial_roles_build_real_codec_payload_without_own_changes(self):
        before = deepcopy((self.values, self.state, self.common))
        result = battle.build_player(self.values, self.state, self.common, 123,
                                     channel=1, server=2)
        heroes = result['player_info']['player_battle_info']['hero_list']
        self.assertEqual([row['hero_type'] for row in heroes], [2, 2, 2])
        self.assertEqual([row['hero_base_info']['id'] for row in heroes], [102003, 108904, 108408])
        raw = (Path(__file__).resolve().parents[2] /
               'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        codec = Codec(raw, sha256(raw).hexdigest())
        packet = codec.encode('p54_pb.sc_54003', result)
        self.assertTrue(packet)
        decoded = codec.decode('p54_pb.sc_54003', packet)
        self.assertEqual(codec.encode('p54_pb.sc_54003', decoded), packet)
        self.assertEqual([row['hero_base_info']['id'] for row in
                          decoded['player_info']['player_battle_info']['hero_list']],
                         [102003, 108904, 108408])
        self.assertEqual((self.values, self.state, self.common), before)

    def test_combo_uses_current_role_membership_and_authoritative_level(self):
        self.common.update(cooperate_unique_skill_id=61, cooperate_unique_skill_level=1)
        battle.build_player(self.values, self.state, self.common, 123, channel=1, server=2)
        self.values[73001] = {'info': {'skill_list': [{'id': 61, 'level': 2,
                                                     'progress_list': []}]}}
        with self.assertRaises(BattleSessionError):
            battle.build_player(self.values, self.state, self.common, 123, channel=1, server=2)
        self.common['cooperate_unique_skill_level'] = 2
        battle.build_player(self.values, self.state, self.common, 123, channel=1, server=2)
        self.common['cooperate_unique_skill_id'] = 1
        with self.assertRaises(BattleSessionError):
            battle.build_player(self.values, self.state, self.common, 123, channel=1, server=2)

    def test_foreign_owner_role_swap_and_pinball_type_are_rejected(self):
        for mutation in ('owner', 'role', 'type', 'opts'):
            common = deepcopy(self.common)
            if mutation == 'owner':
                common['hero_list'][0]['owner_id'] = 124
            elif mutation == 'role':
                common['hero_list'][:2] = list(reversed(common['hero_list'][:2]))
            elif mutation == 'type':
                common['type'] = 603
            else:
                common['opts'] = [1]
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                battle.build_player(self.values, self.state, common, 123, channel=1, server=2)
        self.assertTrue(battle.reserved({'type': 86, 'dest': 999}))
        self.assertFalse(battle.reserved({'type': 603, 'dest': 6100000}))

    def test_resident_overlay_preserves_parent_and_other_activity_windows(self):
        parent = {'activity_id': 331001, 'state': 0, 'start_time': 1,
                  'stop_time': 90, 'sub_activity_id_list': [323801, 323641, 999]}
        unrelated = {'activity_id': 999, 'state': 1, 'start_time': 50, 'stop_time': 150}
        provider = {'activity_list': [parent, unrelated]}
        before = deepcopy(provider)
        rows = {row['activity_id']: row for row in adapter.activity_overlay(provider, 100)['activity_list']}
        self.assertEqual(rows[331001], parent)
        self.assertEqual(rows[999], unrelated)
        self.assertEqual(rows[323801]['state'], 1)
        for ident in (330043, 330044, 330045, 330046):
            self.assertEqual(rows[ident]['state'], 0)
        self.assertNotIn(323641, rows)
        self.assertEqual(provider, before)


if __name__ == '__main__':
    unittest.main()
