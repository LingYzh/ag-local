import copy
import hashlib
from pathlib import Path
import unittest

from v5_server.business import h09_rogueteam as rogue
from v5_server.network.codec import Codec
from v5_server.network.framing import ServerFrame, encode_server_frame


class RogueBattleTests(unittest.TestCase):
    def setUp(self):
        self.state = dict(phase='active', save_id='f8b92d94-d246-405b-888e-92f2a8e42eb7', run_id=1, floor=1,
                          hidden=False, map_id=1, node_id=101, tactic_camp=2,
                          tactic_energy=9, single_cast_max=3, next_attempt=1,
                          unlocked_tech=[], mechanisms={}, next_mechanism=1, treasures=[], other_items=[],
                          nodes=[dict(node_id=101, node_type=1, state=0, param=4101101)])

    def prepared(self):
        return rogue.prepare_battle(self.state, battle_type=78, destination=101,
                                    battle_times=1, bid=2**40, attempt=1)

    def test_absolute_zero_and_single_cast_max_on_loss(self):
        before = copy.deepcopy(self.state)
        active, identity = self.prepared()
        candidate, fact, notifications = rogue.apply_battle_result(
            active, identity, 2, dict(record_data_ids=[80, 88], record_data_numbers=[0, 2]))
        self.assertEqual(self.state, before)
        self.assertEqual(candidate['tactic_energy'], 0)
        self.assertEqual(candidate['single_cast_max'], 3)
        self.assertFalse(fact['victory'])
        self.assertEqual(candidate['nodes'], before['nodes'])
        self.assertEqual(notifications, [(88211, {'id': 2, 'value': 0})])
        self.assertIsNone(candidate['battle_attempt'])

    def test_winner_does_not_itself_complete_or_award(self):
        active, identity = self.prepared()
        candidate, fact, notifications = rogue.apply_battle_result(active, identity, 1, None)
        self.assertTrue(fact['victory'])
        self.assertEqual(candidate['nodes'], self.state['nodes'])
        self.assertEqual(candidate['tactic_energy'], 9)
        self.assertEqual(notifications, [])
        with self.assertRaises(ValueError):
            rogue.apply_battle_result(candidate, identity, 1, None)
        with self.assertRaises(ValueError):
            rogue.prepare_battle(candidate, battle_type=78, destination=101, battle_times=1, bid=10, attempt=1)

    def test_identity_and_report_are_bound_to_attempt(self):
        active, identity = self.prepared()
        for key in ('run_id', 'floor', 'map_id', 'node_id', 'stage', 'bid', 'attempt', 'tactic_camp', 'pending_revision'):
            changed = dict(identity)
            changed[key] += 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                rogue.apply_battle_result(active, changed, 1, None)
        changed = dict(identity, save_id='f8b92d94-d246-405b-888e-92f2a8e42eb8')
        with self.assertRaises(ValueError):
            rogue.apply_battle_result(active, changed, 1, None)
        for report in (dict(record_data_ids=[80, 80], record_data_numbers=[0, 1]),
                       dict(record_data_ids=[88], record_data_numbers=[True]),
                       dict(record_data_ids=[80], record_data_numbers=[])):
            with self.assertRaises(ValueError):
                rogue.apply_battle_result(active, identity, 1, report)
        with self.assertRaises(ValueError):
            rogue.prepare_battle(self.state, battle_type=0, destination=101, battle_times=1, bid=1, attempt=1)
        for bid in (True, 0, 2**52):
            with self.assertRaises(ValueError):
                rogue.prepare_battle(self.state, battle_type=78, destination=101, battle_times=1, bid=bid, attempt=1)
        invalid = dict(self.state, next_attempt=2**64 - 1)
        with self.assertRaises(ValueError):
            rogue.prepare_battle(invalid, battle_type=78, destination=101, battle_times=1, bid=1, attempt=2**64 - 1)
        invalid = dict(self.state, save_id=self.state['save_id'].upper())
        with self.assertRaises(ValueError):
            rogue.prepare_battle(invalid, battle_type=78, destination=101, battle_times=1, bid=1, attempt=1)
        invalid = copy.deepcopy(self.state)
        invalid['nodes'][0]['param'] = 4101201
        with self.assertRaises(ValueError):
            rogue.prepare_battle(invalid, battle_type=78, destination=101, battle_times=1, bid=1, attempt=1)

    def test_real_codec_frames_and_empty_repeated_messages(self):
        raw = Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        codec = Codec(raw, hashlib.sha256(raw).hexdigest())
        active, identity = self.prepared()
        candidate, _, packets = rogue.apply_battle_result(active, identity, 3,
            dict(record_data_ids=[80], record_data_numbers=[0]))
        packets += [(88013, {'attr_list': []}), (88019, {'hero_list': []}),
                    (88015, {'other_info': {'event_type': 1, 'drop_type': 0}}),
                    (88023, {'event_id': 10010, 'opt_list': [{'opt_id': 100101}]}),
                    (88027, {'shop_info': {'event_type': 7, 'drop_type': 0}}),
                    (88217, {'id': 1, 'state': 0}), (88221, {'sign': 1}),
                    (88033, {'treasure_num': 0, 'relic_num': 0, 'coin_num': 0})]
        for index, (command, body) in enumerate(packets, 1):
            raw_body = codec.encode('p88_pb.sc_' + str(command), body)
            frame = encode_server_frame(ServerFrame(command, 0, index, raw_body, 0))
            self.assertGreaterEqual(len(frame), 11)
        self.assertEqual(candidate['tactic_energy'], 0)
        self.assertEqual(codec.encode('p88_pb.sc_88013', {'attr_list': []}), b'')
        for command, body in ((53003, {'achievement_progress': []}),
                              (17023, {'normal_items': [], 'equip_list': [], 'back_home_list': [],
                                       'weapon_list': [], 'rand_item': []}),
                              (54003, {'player_info': {'player_id': 1, 'player_battle_info': {'channel': 1, 'server': 1, 'hero_list': []}}}),
                              (54007, {'battle_start': {'result': 0, 'battle_id': 2**40}}),
                              (54033, {'result': 0})):
            raw_body = codec.encode('p%s_pb.sc_%s' % (command // 1000, command), body)
            self.assertGreaterEqual(len(encode_server_frame(ServerFrame(command, 0, 1, raw_body, 0))), 11)

    def test_pending_head_binds_owner_kind_revision_and_queue(self):
        state = dict(self.state, map_id=1)
        state['pending'] = dict(run_id=1, floor=1, hidden=False, map_id=1, node_id=101,
                                kind='battle', revision=4, payload={},
                                queue=[dict(kind='reward', payload={'choices': [1]})])
        self.assertEqual(rogue.check_pending_action(state, 'battle', 4), state['pending'])
        for kind, revision in (('event', 4), ('reward', 4), ('battle', 5)):
            with self.assertRaises(ValueError):
                rogue.check_pending_action(state, kind, revision)
        other = copy.deepcopy(state)
        other['pending']['node_id'] = 102
        with self.assertRaises(ValueError):
            rogue.validate_pending(other)

    def test_floor_intent_persists_fixed_topology_and_outcomes(self):
        choices = ([dict(node_type=1, param=4101101)] * 2 +
                   [dict(node_type=2, param=4101201)] * 3 +
                   [dict(node_type=7, param=10010)] * 7 +
                   [dict(node_type=5, param=0), dict(node_type=3, param=4101301)])
        intent = rogue.floor_intent(1, choices)
        self.assertEqual(len(intent['nodes']), 14)
        self.assertEqual(intent['nodes'][0]['next_id_list'], [201, 203])
        self.assertEqual(intent['nodes'][-1]['node_id'], 703)
        self.assertEqual(intent, rogue.floor_intent(1, copy.deepcopy(choices)))
        self.assertEqual(rogue.validate_floor_intent(intent), intent)
        raw = Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        codec = Codec(raw, hashlib.sha256(raw).hexdigest())
        body = codec.encode('p88_pb.sc_88001', dict(floor_num=1, floor_state=0, select_node_id=0,
                            map_info=intent['nodes'], template_id=100001, plot_id=0))
        self.assertGreater(len(encode_server_frame(ServerFrame(88001, 0, 1, body, 0))), 11)
        choices[0] = dict(node_type=2, param=4101201)
        with self.assertRaises(ValueError):
            rogue.floor_intent(1, choices)

    def test_run_identity_and_node_adjacency(self):
        metadata = {'_next_run': 2**40, 'active': None}
        candidate, run = rogue.reserve_run_id(metadata)
        self.assertEqual(run, 2**40)
        self.assertEqual(candidate['_next_run'], 2**40 + 1)
        self.assertEqual(metadata['_next_run'], 2**40)
        with self.assertRaises(ValueError):
            rogue.reserve_run_id({'_next_run': 2**64 - 1, 'active': None})
        choices = ([dict(node_type=1, param=4101101)] * 2 +
                   [dict(node_type=2, param=4101201)] * 3 +
                   [dict(node_type=7, param=10010)] * 7 +
                   [dict(node_type=5, param=0), dict(node_type=3, param=4101301)])
        nodes = rogue.floor_intent(1, choices)['nodes']
        state = dict(phase='active', node_id=0, nodes=nodes)
        self.assertEqual(rogue.check_node_selection(state, 102)['node_id'], 102)
        nodes[0]['state'] = 3
        nodes[2]['state'] = 0
        self.assertEqual(rogue.check_node_selection(state, 201)['node_id'], 201)
        nodes[4]['state'] = 0
        with self.assertRaises(ValueError):
            rogue.check_node_selection(state, 205)

    def test_start_is_detached_owned_and_persisted_map(self):
        metadata = {'_next_run': 1, 'active': None, 'single_cast_max': 9, 'unlocked_tech': []}
        choices = ([dict(node_type=1, param=4101101)] * 2 +
                   [dict(node_type=2, param=4101201)] * 3 +
                   [dict(node_type=7, param=10010)] * 7 +
                   [dict(node_type=5, param=0), dict(node_type=3, param=4101301)])
        floor = rogue.floor_intent(1, choices)
        candidate = rogue.start_default_run(metadata, self.state['save_id'],
                                             [{'hero_id': 1049, 'temp_id': 0}], {1049}, floor, started_at=1800000000)
        self.assertIsNone(metadata['active'])
        self.assertEqual(candidate['_next_run'], 2)
        self.assertEqual(candidate['active']['run_id'], 1)
        self.assertEqual(candidate['active']['single_cast_max'], 9)
        self.assertEqual(candidate['active']['nodes'], floor['nodes'])
        packets = rogue.initialization_notifications(candidate)
        self.assertEqual([cmd for cmd, _ in packets], [88001, 88013, 88019, 88211])
        raw = Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        codec = Codec(raw, hashlib.sha256(raw).hexdigest())
        for command, obj in packets:
            body = codec.encode('p88_pb.sc_' + str(command), obj)
            encode_server_frame(ServerFrame(command, 0, 1, body, 0))
        self.assertEqual(len(rogue.preflight_frames(codec, packets, 5)), len(packets))
        self.assertEqual(len(rogue.preflight_frames(codec, rogue.start_notifications(candidate, tutorial_skip=True), 5)), 8)
        with self.assertRaises(Exception):
            rogue.preflight_frames(codec, packets + [(88211, {'id': -1, 'value': 0})], 5)
        self.assertIsNone(metadata['active'])
        room = rogue.select_battle_node(candidate['active'], 102)
        active, identity = rogue.prepare_battle(room, battle_type=78, destination=102,
                                                battle_times=1, bid=2**40, attempt=1)
        won, _, _ = rogue.apply_battle_result(active, identity, 1, None)
        reward = rogue.prepare_battle_treasure_reward(won, [1410101, 1410102, 1410103], 10, set())
        reward_frames = rogue.battle_reward_notifications(won, reward)
        self.assertEqual(reward_frames[0], (88033, {'treasure_num': 1, 'relic_num': 0, 'coin_num': 40}))
        self.assertEqual(len(rogue.preflight_frames(codec, reward_frames, 10)), 5)
        self.assertEqual(reward['attrs'][6], 140)
        self.assertEqual(reward['room_passed_count'], 0)
        self.assertEqual(reward['nodes'][1]['state'], 2)
        self.assertEqual(reward['pending']['payload']['candidates'], [1410101, 1410102, 1410103])
        recovery = dict(candidate, active=reward)
        command, data = rogue.initialization_notifications(recovery)[-1]
        self.assertEqual(command, 88015)
        self.assertEqual(data['other_info']['param_list'][0]['param'], 1410101)
        encode_server_frame(ServerFrame(command, 0, 1, codec.encode('p88_pb.sc_88015', data), 0))
        with self.assertRaises(ValueError):
            rogue.finish_room_basic(reward, 10)
        with self.assertRaises(ValueError):
            rogue.prepare_battle_treasure_reward(reward, [1410101, 1410102, 1410103], 10, set())
        claimed, effects, notifications = rogue.claim_battle_treasure(reward, 1, 1410101, set())
        self.assertEqual(effects, {'collection_add': 1410101, 'requires_outside_frame': True})
        self.assertEqual(claimed['treasures'], [{'id': 1410101, 'rare': 1}])
        self.assertEqual(claimed['room_passed_count'], 1)
        self.assertEqual(len(rogue.preflight_frames(codec, notifications, 20)), 6)
        follow = rogue.select_battle_node(claimed, 201)
        resumed, battle2 = rogue.prepare_battle(follow, battle_type=78, destination=201,
                                                battle_times=1, bid=2**40 + 1, attempt=2)
        self.assertEqual(battle2['stage'], 4101201)
        self.assertEqual(resumed['treasures'], [{'id': 1410101, 'rare': 1}])
        from v5_server.business.h09_rogueteam_rules import CLIENT_AFFIX_ITEMS
        self.assertEqual(CLIENT_AFFIX_ITEMS['1410101']['params'], [71101, 1, 3])
        won2, _, _ = rogue.apply_battle_result(resumed, battle2, 1, None)
        reward2 = rogue.prepare_battle_treasure_reward(won2, [1420101, 1420102, 1420103], 11, {1410101})
        claimed2, _, _ = rogue.claim_battle_treasure(reward2, 2, 1420101, {1410101})
        self.assertEqual(claimed2['attrs'][6], 220)
        self.assertEqual(claimed2['room_passed_count'], 2)
        with self.assertRaises(ValueError):
            rogue.claim_battle_treasure(claimed, 1, 1410101, set())
        room['nodes'][0]['state'] = 1
        finished = rogue.finish_room_basic(room, 10)
        self.assertEqual(finished['node_id'], 0)
        self.assertEqual(finished['room_passed_count'], 1)
        self.assertEqual(finished['attrs'][1], 10)
        self.assertEqual(finished['nodes'][2]['state'], 0)
        blocked = copy.deepcopy(room)
        blocked['pending'] = {'kind': 'reward'}
        with self.assertRaises(ValueError):
            rogue.finish_room_basic(blocked, 10)
        with self.assertRaises(ValueError):
            rogue.start_default_run(metadata, self.state['save_id'],
                                    [{'hero_id': 1049, 'temp_id': 0}], set(), floor, started_at=1800000000)

    def test_event_fixed_branch_cannot_skip_or_claim_unknown_reward(self):
        choices = ([dict(node_type=1, param=4101101)] * 2 +
                   [dict(node_type=2, param=4101201)] * 3 +
                   [dict(node_type=7, param=10010)] * 7 +
                   [dict(node_type=5, param=0), dict(node_type=3, param=4101301)])
        meta = rogue.start_default_run({'_next_run': 1, 'active': None, 'single_cast_max': 0, 'unlocked_tech': []}, self.state['save_id'],
                                        [{'hero_id': 1049, 'temp_id': 0}], {1049}, rogue.floor_intent(1, choices), started_at=1800000000)
        state = meta['active']
        state['nodes'][0]['state'] = 3
        state['nodes'][2]['state'] = 3
        state['nodes'][5]['state'] = 0
        event = rogue.open_event_10010(state, 302)
        raw = Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        codec = Codec(raw, hashlib.sha256(raw).hexdigest())
        self.assertEqual(rogue.event_notifications(event, opening=True)[-1][0], 88023)
        rogue.preflight_frames(codec, rogue.event_notifications(event, opening=True), 1)
        for option in (0, 100102):
            with self.assertRaises(ValueError):
                rogue.choose_event_10010(event, 1, option)
        after = rogue.choose_event_10010(event, 1, 100101)
        self.assertEqual(after['attrs'][7], 4)
        self.assertEqual(after['pending']['payload']['event_id'], 10011)
        meta['active'] = after
        self.assertEqual(rogue.initialization_notifications(meta)[-1],
                         (88023, {'event_id': 10011, 'opt_list': []}))
        with self.assertRaises(ValueError):
            rogue.choose_event_10010(after, 1, 0, finish_gain=10)
        closed = rogue.choose_event_10010(after, 2, 0, finish_gain=10)
        self.assertIsNone(closed['pending'])
        self.assertEqual(closed['room_passed_count'], 1)
        self.assertEqual(rogue.event_notifications(closed, opening=False)[-1][1]['event_id'], 0)
        rogue.preflight_frames(codec, rogue.event_notifications(closed, opening=False), 1)

    def test_boss_queue_keeps_room_unfinished_after_first_choice(self):
        choices = ([dict(node_type=1, param=4101101)] * 2 +
                   [dict(node_type=2, param=4101201)] * 3 +
                   [dict(node_type=7, param=10010)] * 7 +
                   [dict(node_type=5, param=0), dict(node_type=3, param=4101301)])
        metadata = {'_next_run': 1, 'active': None, 'single_cast_max': 0, 'unlocked_tech': []}
        state = rogue.start_default_run(metadata, self.state['save_id'],
                [{'hero_id': 1049, 'temp_id': 0}], {1049}, rogue.floor_intent(1, choices), started_at=1800000000)['active']
        state['node_id'] = 703
        for node in state['nodes']:
            node['state'] = 2
        state['nodes'][-1]['state'] = 0
        active, identity = rogue.prepare_battle(state, battle_type=78, destination=703,
                                                 battle_times=1, bid=123, attempt=1)
        won, _, _ = rogue.apply_battle_result(active, identity, 1, None)
        pending = rogue.prepare_battle_treasure_reward(won, [1431201, 1431301, 1431401], 10, set(),
                                                       relic_choices=[1310001, 1310002, 1310003])
        self.assertEqual(pending['pending']['payload']['drop_type'], 2)
        claimed, _, first_frames = rogue.claim_battle_treasure(pending, 1, 1431201, set())
        self.assertEqual(claimed['room_passed_count'], 0)
        self.assertEqual(claimed['pending']['payload']['reward_type'], 'relic')
        self.assertEqual(claimed['pending']['revision'], 2)
        with self.assertRaises(ValueError):
            rogue.claim_battle_treasure(claimed, 1, 1431201, set())
        packets = rogue.initialization_notifications(dict(metadata, active=claimed))
        self.assertEqual(packets[-1][1]['other_info']['event_type'], 2)
        raw = Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        codec = Codec(raw, hashlib.sha256(raw).hexdigest())
        self.assertEqual(first_frames[0], (88201, {'result': 0, 'window_opt': False}))
        self.assertEqual(first_frames[-1][0], 88015)
        self.assertEqual(len(rogue.preflight_frames(codec, first_frames, 30)), len(first_frames))
        with self.assertRaises(ValueError):
            rogue.claim_basic_battle_relic(claimed, 2, 1310002, {1431201})
        complete, effect, frames = rogue.claim_basic_battle_relic(claimed, 2, 1310001, {1431201})
        self.assertEqual(complete['room_passed_count'], 1)
        self.assertEqual(complete['attrs'][19], 1300)
        self.assertEqual(effect['collection_add'], 1310001)
        self.assertEqual(complete['other_items'], [1310001])
        self.assertEqual(frames[-1], (88221, {'sign': 1}))
        floor2 = ([dict(node_type=1, param=4102101)] * 2 +
                  [dict(node_type=2, param=4102201)] * 3 +
                  [dict(node_type=7, param=10040)] * 2 +
                  [dict(node_type=7, param=10040), dict(node_type=8, param=60020), dict(node_type=7, param=10040)] +
                  [dict(node_type=7, param=10040)] * 2 +
                  [dict(node_type=5, param=0), dict(node_type=3, param=4102301)])
        next_state = rogue.advance_floor(complete, rogue.floor_intent(2, floor2))
        self.assertEqual(next_state['floor'], 2)
        self.assertEqual(next_state['other_items'], [1310001])
        self.assertEqual(len(rogue.preflight_frames(codec, rogue.next_floor_notifications(next_state), 8)), 2)
        with self.assertRaises(ValueError):
            rogue.advance_floor(claimed, rogue.floor_intent(2, floor2))

    def test_shop_leave_only_accepts_its_own_zero_index(self):
        choices = ([dict(node_type=1, param=4101101)] * 2 +
                   [dict(node_type=2, param=4101201)] * 3 +
                   [dict(node_type=7, param=10010)] * 7 +
                   [dict(node_type=5, param=0), dict(node_type=3, param=4101301)])
        meta = {'_next_run': 1, 'active': None, 'single_cast_max': 0, 'unlocked_tech': []}
        state = rogue.start_default_run(meta, self.state['save_id'],
                [{'hero_id': 1049, 'temp_id': 0}], {1049}, rogue.floor_intent(1, choices), started_at=1800000000)['active']
        next(n for n in state['nodes'] if n['node_id'] == 502)['state'] = 3
        next(n for n in state['nodes'] if n['node_id'] == 603)['state'] = 0
        shop = rogue.open_basic_shop(state, 603, [1410101, 1410102, 1310001, 1310002], 10, set())
        self.assertEqual(rogue.initialization_notifications(dict(meta, active=shop))[-1][0], 88027)
        with self.assertRaises(ValueError):
            rogue.leave_basic_shop(shop, 1, 1)
        with self.assertRaises(ValueError):
            rogue.authorize_pending_action(shop, 'shop_refresh', 1, None)
        bought, effect, frames = rogue.buy_basic_shop_item(shop, 1, 1, set())
        self.assertEqual(bought['attrs'][6], 0)
        self.assertEqual(bought['pending']['revision'], 2)
        self.assertEqual(effect['collection_add'], 1410101)
        with self.assertRaises(ValueError):
            rogue.buy_basic_shop_item(bought, 2, 1, set())
        raw = Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        codec = Codec(raw, hashlib.sha256(raw).hexdigest())
        self.assertEqual(len(rogue.preflight_frames(codec, frames, 3)), len(frames))
        self.assertEqual(len(rogue.preflight_frames(codec, rogue.shop_open_notifications(shop), 3)), 4)
        bought_left = rogue.leave_basic_shop(bought, 2, 0)
        self.assertEqual(bought_left['room_passed_count'], 1)
        self.assertEqual(len(rogue.preflight_frames(codec, rogue.shop_leave_notifications(bought_left), 10)), 4)
        poor = copy.deepcopy(shop)
        poor['attrs'][6] = 99
        poor['pending']['payload']['balance'] = 99
        with self.assertRaises(ValueError):
            rogue.buy_basic_shop_item(poor, 1, 1, set())
        self.assertEqual(poor['attrs'][6], 99)
        rich = copy.deepcopy(shop)
        rich['attrs'][6] = 200
        rich['pending']['payload']['balance'] = 200
        relic, relic_effect, _ = rogue.buy_basic_shop_item(rich, 1, 3, set())
        self.assertEqual(relic['attrs'][6], 0)
        self.assertEqual(relic['attrs'][19], 1300)
        self.assertEqual(relic_effect['collection_add'], 1310001)
        left = rogue.leave_basic_shop(shop, 1, 0)
        self.assertEqual(left['room_passed_count'], 1)
        self.assertEqual(left['attrs'][6], 100)
        self.assertIsNone(left['pending'])

    def test_default_ending_choice_binds_specific_final_stage(self):
        first = ([dict(node_type=1, param=4101101)] * 2 +
                 [dict(node_type=2, param=4101201)] * 3 +
                 [dict(node_type=7, param=10010)] * 7 +
                 [dict(node_type=5, param=0), dict(node_type=3, param=4101301)])
        last = ([dict(node_type=1, param=4103101)] * 2 +
                [dict(node_type=2, param=4103201)] * 3 +
                [dict(node_type=7, param=10080)] * 7 +
                [dict(node_type=8, param=60010), dict(node_type=4, param=4103303)])
        meta = {'_next_run': 1, 'active': None, 'single_cast_max': 0, 'unlocked_tech': []}
        state = rogue.start_default_run(meta, self.state['save_id'],
                [{'hero_id': 1049, 'temp_id': 0}], {1049}, rogue.floor_intent(1, first), started_at=1800000000)['active']
        state.update(floor=3, map_id=3, nodes=rogue.floor_intent(3, last)['nodes'])
        next(n for n in state['nodes'] if n['node_id'] == 502)['state'] = 3
        next(n for n in state['nodes'] if n['node_id'] == 603)['state'] = 0
        event = rogue.open_default_ending_event(state, 603)
        selected = rogue.choose_default_ending(event, 1, 600101)
        self.assertEqual(selected['ending_id'], 1)
        self.assertEqual(next(n for n in selected['nodes'] if n['node_id'] == 703)['param'], 4103301)
        closed = rogue.choose_default_ending(selected, 2, 0, finish_gain=10)
        self.assertIsNone(closed['pending'])
        for node in closed['nodes']:
            if node['node_id'] != 703 and node['state'] == 0:
                node['state'] = 2
        chosen = rogue.select_battle_node(closed, 703)
        battle, identity = rogue.prepare_battle(chosen, battle_type=78, destination=703,
                                                 battle_times=1, bid=9, attempt=1)
        won, _, _ = rogue.apply_battle_result(battle, identity, 1, None)
        ending = rogue.finish_default_final_boss(won, 10)
        self.assertEqual(ending['phase'], 'ending_plot')
        self.assertEqual(rogue.initialization_notifications(dict(meta, active=ending))[-1],
                         (88217, {'id': 1, 'state': 0}))
        raw = Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        codec = Codec(raw, hashlib.sha256(raw).hexdigest())
        self.assertEqual(len(rogue.preflight_frames(codec, rogue.final_boss_notifications(ending), 1)), 5)
        self.assertEqual(rogue.final_boss_notifications(ending)[-1], (88221, {'sign': 1}))
        self.assertEqual(rogue.ending_next_notifications(ending)[-1], (88217, {'id': 1, 'state': 0}))
        ready = rogue.confirm_default_ending_plot(ending)
        self.assertEqual(rogue.initialization_notifications(dict(meta, active=ready))[-1],
                         (88217, {'id': 1, 'state': 1}))
        settlement_meta = dict(meta, _next_run=2, active=ready)
        with self.assertRaises(ValueError):
            rogue.prepare_default_settlement(dict(meta, _next_run=2, active=ending), 1800000120, {}, [], 1)
        forged = copy.deepcopy(settlement_meta)
        forged['active']['final_battle']['identity']['run_id'] = 2
        with self.assertRaises(ValueError):
            rogue.prepare_default_settlement(forged, 1800000120, {}, [], 1)
        settled, report, effect = rogue.prepare_default_settlement(settlement_meta, 1800000120, {}, [], 1)
        self.assertIsNone(settled['active'])
        self.assertEqual(report['total_time'], 120)
        self.assertEqual(report['collection_list'], [{'type': 5, 'item_list': [1]}])
        self.assertEqual(effect['receipt_identity']['run_id'], 1)
        self.assertEqual(effect['max_difficulty'], 2)
        self.assertEqual(len(rogue.preflight_frames(codec, [(88307, report)], 1)), 1)
        with self.assertRaises(ValueError):
            rogue.prepare_default_settlement(settled, 1800000120, {}, [], 1)

    def test_threshold_mechanism_uses_two_victories_and_restores_only_its_bonus(self):
        choices = ([dict(node_type=1, param=4101101)] * 2 +
                   [dict(node_type=2, param=4101201)] * 3 +
                   [dict(node_type=1, param=4101102)] * 7 +
                   [dict(node_type=5, param=0), dict(node_type=3, param=4101301)])
        metadata = {'_next_run': 1, 'active': None, 'single_cast_max': 0, 'unlocked_tech': []}
        state = rogue.start_default_run(metadata, self.state['save_id'],
                [{'hero_id': 1049, 'temp_id': 0}], {1049}, rogue.floor_intent(1, choices), started_at=1800000000)['active']
        state['attrs'][1] = 90
        state['mech_total'] = 90
        selected = rogue.select_battle_node(state, 102)
        active, identity = rogue.prepare_battle(selected, battle_type=78, destination=102, battle_times=1, bid=1, attempt=1)
        won, _, _ = rogue.apply_battle_result(active, identity, 1, None)
        reward = rogue.prepare_battle_treasure_reward(won, [1410101, 1410102, 1410103], 10, set())
        pending, _, _ = rogue.claim_battle_treasure(reward, 1, 1410101, set(), mechanism_choices=[1200001, 1200002, 1200003])
        self.assertEqual(pending['room_passed_count'], 0)
        self.assertEqual(pending['attrs'][1], 90)
        self.assertEqual(rogue.initialization_notifications(dict(metadata, active=pending))[-1][1]['other_info']['event_type'], 11)
        enabled, _, frames = rogue.claim_threshold_mechanism(pending, 2, 1200003, {1410101})
        self.assertEqual(enabled['room_passed_count'], 1)
        self.assertEqual(enabled['attrs'][1], 0)
        self.assertEqual(rogue.battle_treasure_weights(enabled), [750, 220, 70, 30])
        self.assertEqual(enabled['mechanisms']['1200003']['remaining'], 2)
        raw = Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        codec = Codec(raw, hashlib.sha256(raw).hexdigest())
        rogue.preflight_frames(codec, frames, 1)
        selected2 = rogue.select_battle_node(enabled, 201)
        active2, identity2 = rogue.prepare_battle(selected2, battle_type=78, destination=201, battle_times=1, bid=2, attempt=2)
        failed, _, _ = rogue.apply_battle_result(active2, identity2, 2, None)
        self.assertEqual(failed['mechanisms']['1200003']['remaining'], 2)
        retry, identity3 = rogue.prepare_battle(failed, battle_type=78, destination=201, battle_times=1, bid=3, attempt=3)
        won2, _, _ = rogue.apply_battle_result(retry, identity3, 1, None)
        reward2 = rogue.prepare_battle_treasure_reward(won2, [1420101, 1420102, 1420103], 10, {1410101, 1200003})
        self.assertEqual(reward2['mechanisms']['1200003']['remaining'], 1)
        self.assertEqual(rogue.battle_treasure_weights(reward2), [750, 220, 70, 30])
        closed, _, _ = rogue.claim_battle_treasure(reward2, 3, 1420101, {1410101, 1200003})
        selected3 = rogue.select_battle_node(closed, 302)
        active3, identity4 = rogue.prepare_battle(selected3, battle_type=78, destination=302, battle_times=1, bid=4, attempt=4)
        won3, _, _ = rogue.apply_battle_result(active3, identity4, 1, None)
        reward3 = rogue.prepare_battle_treasure_reward(won3, [1410102, 1410103, 1410104], 10, {1410101, 1420101, 1200003})
        self.assertNotIn('1200003', reward3['mechanisms'])
        self.assertNotIn(1200003, reward3['other_items'])
        self.assertEqual(rogue.battle_treasure_weights(reward3), [750, 200, 50, 10])
        self.assertEqual([x[0] for x in rogue.battle_reward_notifications(won3, reward3)][1:3], [88021, 88205])

    def test_shop_discount_mechanism_uses_fixed_offers_then_expires(self):
        choices = ([dict(node_type=1, param=4101101)] * 2 +
                   [dict(node_type=2, param=4101201)] * 3 +
                   [dict(node_type=7, param=10010)] * 7 +
                   [dict(node_type=5, param=0), dict(node_type=3, param=4101301)])
        meta = {'_next_run': 1, 'active': None, 'single_cast_max': 0, 'unlocked_tech': []}
        state = rogue.start_default_run(meta, self.state['save_id'],
                [{'hero_id': 1049, 'temp_id': 0}], {1049}, rogue.floor_intent(1, choices), started_at=1800000000)['active']
        state['node_id'] = 102
        state['nodes'][0]['state'] = 1
        state['attrs'][1], state['mech_total'] = 90, 90
        pending = rogue.prepare_threshold_mechanism(state, 10, [1200001, 1200002, 1200003], set())
        active, _, _ = rogue.claim_threshold_mechanism(pending, 1, 1200001, set())
        self.assertEqual(active['attrs'][25], 1)
        next(n for n in active['nodes'] if n['node_id'] == 502)['state'] = 3
        next(n for n in active['nodes'] if n['node_id'] == 603)['state'] = 0
        with self.assertRaises(ValueError):
            rogue.open_basic_shop(active, 603, [1410101, 1410102, 1310001, 1310002], 10, {1200001})
        shop = rogue.open_basic_shop(active, 603, [1410101, 1410102, 1310001, 1310002], 10,
                                     {1200001}, discounts=[50, 60, 70, 90])
        self.assertNotIn(1200001, shop['other_items'])
        self.assertNotIn(25, shop['attrs'])
        self.assertEqual(shop['pending']['payload']['discount_acquisition'], 1)
        bought, _, _ = rogue.buy_basic_shop_item(shop, 2, 1, {1200001})
        self.assertEqual(bought['attrs'][6], 50)
        self.assertEqual(bought['pending']['payload']['offers'][0]['discount'], 50)

    def test_event_mechanism_keeps_extra_event_until_last_head(self):
        choices = ([dict(node_type=1, param=4101101)] * 2 +
                   [dict(node_type=2, param=4101201)] * 3 +
                   [dict(node_type=7, param=10010)] * 7 +
                   [dict(node_type=5, param=0), dict(node_type=3, param=4101301)])
        meta = {'_next_run': 1, 'active': None, 'single_cast_max': 0, 'unlocked_tech': []}
        state = rogue.start_default_run(meta, self.state['save_id'],
                [{'hero_id': 1049, 'temp_id': 0}], {1049}, rogue.floor_intent(1, choices), started_at=1800000000)['active']
        state['node_id'], state['nodes'][0]['state'] = 102, 1
        state['attrs'][1], state['mech_total'] = 90, 90
        pending = rogue.prepare_threshold_mechanism(state, 10, [1200001, 1200002, 1200003], set())
        active, _, _ = rogue.claim_threshold_mechanism(pending, 1, 1200002, set())
        next(n for n in active['nodes'] if n['node_id'] == 201)['state'] = 3
        next(n for n in active['nodes'] if n['node_id'] == 302)['state'] = 0
        with self.assertRaises(ValueError):
            rogue.open_event_10010(active, 302)
        event = rogue.open_event_10010(active, 302, extra_event=10010)
        self.assertNotIn(1200002, event['other_items'])
        self.assertNotIn(27, event['attrs'])
        self.assertEqual(event['pending']['queue'][0]['payload']['source_acquisition'], 1)
        first = rogue.choose_event_10010(event, 2, 100101)
        extra = rogue.choose_event_10010(first, 3, 0)
        self.assertEqual(extra['room_passed_count'], 1)
        self.assertEqual(extra['pending']['payload']['event_id'], 10010)
        second = rogue.choose_event_10010(extra, 4, 100101)
        closed = rogue.choose_event_10010(second, 5, 0, finish_gain=10)
        self.assertEqual(closed['room_passed_count'], 2)

    def test_extra_event_10040_has_exact_gold_and_no_early_step(self):
        choices = ([dict(node_type=1, param=4101101)] * 2 +
                   [dict(node_type=2, param=4101201)] * 3 +
                   [dict(node_type=7, param=10040)] * 7 +
                   [dict(node_type=5, param=0), dict(node_type=3, param=4101301)])
        meta = {'_next_run': 1, 'active': None, 'single_cast_max': 0, 'unlocked_tech': []}
        state = rogue.start_default_run(meta, self.state['save_id'],
                [{'hero_id': 1049, 'temp_id': 0}], {1049}, rogue.floor_intent(1, choices), started_at=1800000000)['active']
        state['node_id'], state['nodes'][0]['state'] = 102, 1
        state['attrs'][1], state['mech_total'] = 90, 90
        pending = rogue.prepare_threshold_mechanism(state, 10, [1200001, 1200002, 1200003], set())
        active, _, _ = rogue.claim_threshold_mechanism(pending, 1, 1200002, set())
        next(n for n in active['nodes'] if n['node_id'] == 201)['state'] = 3
        next(n for n in active['nodes'] if n['node_id'] == 302)['state'] = 0
        event = rogue.open_event_10040(active, 302, extra_event=10040)
        for revision, option in ((2, 100402), (3, 100421)):
            event = rogue.choose_event_10040(event, revision, option)
        event = rogue.choose_event_10040(event, 4, 0)
        self.assertEqual(event['room_passed_count'], 1)
        for revision, option in ((5, 100402), (6, 100421)):
            event = rogue.choose_event_10040(event, revision, option)
        closed = rogue.choose_event_10040(event, 7, 0, finish_gain=10)
        self.assertEqual(closed['room_passed_count'], 2)
        self.assertEqual(closed['attrs'][6], 400)

    def test_pending_rejects_cross_kind_and_empty_recruit(self):
        state = dict(self.state)
        state['pending'] = dict(run_id=1, floor=1, hidden=False, map_id=1, node_id=101,
                                kind='recruit', revision=1, payload={'candidates': [1049]}, queue=[])
        for action, value in (('event_option', 0), ('shop_leave', 0), ('recruit', []), ('recruit', [9999])):
            with self.assertRaises(ValueError):
                rogue.authorize_pending_action(state, action, 1, value)
        self.assertEqual(rogue.authorize_pending_action(state, 'recruit', 1, [1049])['kind'], 'recruit')


if __name__ == '__main__':
    unittest.main()
