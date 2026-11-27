"""Pure story-map and alternate-ending flows; no SQL facade or native client."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from v5_server.business import h09_rogueteam as rt
from v5_server.business import h09_rogueteam_events as ev
from v5_server.business import h09_rogueteam_event_data as ed
from tests.network.test_h09_rogueteam_natural_run import (
    NaturalRunDriver,
    _build_floor_choices,
    _forbid_rng,
    _json_cold_roundtrip,
    _zero_cross_run_context,
)


class StoryRunDriver(NaturalRunDriver):
    def preflight(self, frames):
        self.raw_frames.extend(frames)
        return super().preflight(frames)

    def start(self, floor1_overrides, *, started_at=1700001000):
        self.raw_frames = []
        return super().start(floor1_overrides, started_at=started_at)

    def available_mechanism_choices(self):
        available = sorted(rt._MECHANISM_IDS.difference(self.state['other_items']))
        assert len(available) >= 3, (self.state['other_items'], available)
        return available[:3]

    @staticmethod
    def cold_equivalent(function, state, *args, **kwargs):
        def call(value):
            return function(value, *args, **kwargs)

        with patch('random.Random.randint', _forbid_rng), \
             patch('random.Random.choice', _forbid_rng), \
             patch('random.Random.sample', _forbid_rng), \
             patch('random.Random.random', _forbid_rng):
            cold = call(_json_cold_roundtrip(state))
        with patch('random.Random.randint', _forbid_rng), \
             patch('random.Random.choice', _forbid_rng), \
             patch('random.Random.sample', _forbid_rng), \
             patch('random.Random.random', _forbid_rng):
            live = call(deepcopy(state))
        assert cold == live
        return live

    def resolve_choice_room(self, node_id, option_id, *, finish_gain=15, claim_mechanism_id=1200001):
        extra_event = 20070 if '1200002' in self.state['mechanisms'] else None
        options = [option_id]
        if extra_event is not None:
            options.append(200702)
        return self.resolve_choice_event(
            node_id, options, extra_event=extra_event, finish_gain=finish_gain,
            mechanism_choices=self.available_mechanism_choices(),
            claim_mechanism_id=claim_mechanism_id)

    def resolve_story_event(self, target, choices, *, cold_switch=True, switch_on_signal=True, on_open=None):
        opened, effect, frames = self.cold_equivalent(
            rt.open_story_event, self.state, target,
            cross_run_context=_zero_cross_run_context())
        self.preflight(frames)
        self.state = opened
        if on_open is not None:
            on_open(self.state, effect)
        used = 0
        transitions = 0
        while self.state.get('pending') is not None:
            transitions += 1
            assert transitions <= 16
            pending = self.state['pending']
            if pending['kind'] == 'mechanism':
                self._pick_mechanism()
                continue
            assert pending['kind'] == 'event'
            options = pending['payload']['options']
            if options:
                assert used < len(choices), (pending['payload']['event_id'], options, choices)
                option = choices[used]
                assert option in options, (pending['payload']['event_id'], options, option)
                used += 1
            else:
                option = 0
            story_opt = ed.EVENT_OPTIONS.get(option)
            has_switch = bool(story_opt and any(
                ed.EFFECTS.get(effect_id, {}).get('action') in (19, 20)
                for effect_id in story_opt['effect_ids']))
            closes_room = (option == 0 or ev.effective_jump_event_id(option) == 0 or has_switch)
            closes_room = closes_room and not pending['queue']
            finish_gain = 15 if closes_room else None
            mechanism_choices = None
            if closes_room and self.state['attrs'][1] + rt._effective_step_gain(self.state, finish_gain) >= self.state['attrs'][20]:
                mechanism_choices = self.available_mechanism_choices()
            intent = (ev.build_event_intent(
                self.state, option, rng=self.rng, story_mode=True) if option else None)
            next_state, step_effect, step_frames = self.cold_equivalent(
                rt.choose_story_event, self.state, pending['revision'], option,
                event_intent=intent, cross_run_context=_zero_cross_run_context(),
                finish_gain=finish_gain, mechanism_choices=mechanism_choices,
                collection=self.collection_set)
            self.preflight(step_frames)
            self._record_external_effect(f'story:{pending["payload"]["event_id"]}:{option}', step_effect)
            self.state = next_state
        self.assert_story_choice_count(used, choices)
        if switch_on_signal and self.state.get('map_switch') is not None:
            self.switch_story_map(self.state['map_switch']['sign'], cold=cold_switch)
        return self.state

    @staticmethod
    def assert_story_choice_count(used, choices):
        assert used == len(choices), (used, choices)

    def switch_story_map(self, sign, *, cold=True):
        if cold:
            cold_state = _json_cold_roundtrip(self.state)
            with patch('random.Random.randint', _forbid_rng), \
                 patch('random.Random.choice', _forbid_rng), \
                 patch('random.Random.sample', _forbid_rng), \
                 patch('random.Random.random', _forbid_rng):
                cold_result = rt.switch_story_map(cold_state, sign)
                cold_snapshot = rt.initialization_notifications({'active': cold_result[0]})
            live_result = rt.switch_story_map(deepcopy(self.state), sign)
            live_snapshot = rt.initialization_notifications({'active': live_result[0]})
            assert cold_result == live_result
            assert cold_snapshot == live_snapshot
        else:
            live_result = rt.switch_story_map(self.state, sign)
        candidate, _effect, frames = live_result
        self.preflight(frames)
        self.state = candidate
        return candidate


class RogueStoryRoutesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tests.network.test_h09_rogueteam_natural_run import _load_codec
        cls.codec = _load_codec()

    def _driver_at_floor2_story(self, *, mechanism_before_story=False):
        driver = StoryRunDriver(self.codec, seed=20261114)
        floor1 = {
            302: {'node_type': 7, 'param': 10010},
            401: {'node_type': 7, 'param': 10010},
            502: {'node_type': 7, 'param': 10010},
        }
        driver.start(floor1)
        if mechanism_before_story:
            driver.enter_and_win_battle(102, step_gain=10)
            driver.enter_and_win_battle(203, step_gain=10)
            driver.resolve_choice_event(302, [100101], finish_gain=12)
            driver.resolve_choice_event(401, [100101], finish_gain=12)
            driver.resolve_choice_event(502, [100101], finish_gain=12)
            driver.visit_shop(603, step_gain=11, buy_indices=())
            driver.enter_and_win_battle(703, step_gain=12)
            self.assertEqual(driver.state['mech_total'], 79)
        else:
            driver.enter_and_win_battle(102, step_gain=15)
            driver.enter_and_win_battle(203, step_gain=15)
            driver.resolve_choice_event(302, [100101], finish_gain=15)
            driver.resolve_choice_event(401, [100101], finish_gain=15)
            driver.resolve_choice_event(502, [100101], finish_gain=15)
            driver.visit_shop(603, step_gain=15, buy_indices=())
            driver.enter_and_win_battle(703, step_gain=15)

        floor2 = {
            302: {'node_type': 7, 'param': 10080},
            502: {'node_type': 7, 'param': 10080},
        }
        driver.advance_to_next_floor(2, floor2)
        battle_gain = 10 if mechanism_before_story else 15
        driver.enter_and_win_battle(102, step_gain=battle_gain,
                                    mechanism_choices=driver.available_mechanism_choices())
        driver.enter_and_win_battle(203, step_gain=battle_gain,
                                    mechanism_choices=driver.available_mechanism_choices())
        driver.resolve_choice_room(
            302, 100802, finish_gain=15,
            claim_mechanism_id=1200002 if mechanism_before_story else 1200001)
        return driver

    def _finish_floor2(self, driver):
        driver.resolve_choice_room(502, 100802, finish_gain=15)
        driver.visit_shop(603, step_gain=15, buy_indices=(),
                          mechanism_choices=driver.available_mechanism_choices())
        driver.enter_and_win_battle(703, step_gain=15,
                                    mechanism_choices=driver.available_mechanism_choices())
        self.assertEqual(driver.state['floor'], 2)
        self.assertEqual(driver.state['floor_state'], 1)

    def _advance_and_finish_floor3_before_ending(self, driver):
        floor3 = {
            302: {'node_type': 7, 'param': 20070},
            401: {'node_type': 7, 'param': 20070},
            502: {'node_type': 7, 'param': 20070},
        }
        driver.advance_to_next_floor(3, floor3)
        driver.enter_and_win_battle(102, step_gain=15, mechanism_choices=driver.available_mechanism_choices())
        driver.enter_and_win_battle(203, step_gain=15, mechanism_choices=driver.available_mechanism_choices())
        driver.resolve_choice_room(302, 200702, finish_gain=15)
        driver.resolve_choice_room(401, 200702, finish_gain=15)
        driver.resolve_choice_room(502, 200702, finish_gain=15)

    @staticmethod
    def _illustrated_collection(driver):
        buckets = {}
        for item_id in driver.new_collection:
            prefix = str(item_id)[:2]
            illustrated_type = {'12': 4, '13': 3, '14': 1}.get(prefix)
            if illustrated_type is None:
                continue
            values = buckets.setdefault(illustrated_type, [])
            if item_id not in values:
                values.append(item_id)
        return buckets

    def _finish_ending(self, driver, ending_id, option_id):
        if ending_id == 6:
            self.assertGreaterEqual(max(driver.state['mech_total'], driver.state['attrs'][1]), 300)
        ended_event = driver.resolve_story_event(603, [option_id])
        self.assertEqual(ended_event['ending_id'], ending_id)
        self.assertEqual(next(n for n in ended_event['nodes'] if n['node_id'] == 703)['param'],
                         {1: 4103301, 2: 4103302, 3: 4103303, 6: 4103304}[ending_id])
        worldline = {1: 4001, 2: 4002, 3: 4003, 6: 4004}[ending_id]
        self.assertIn((88215, {'id': worldline}), driver.raw_frames)
        premature = deepcopy(ended_event)
        with self.assertRaises(ValueError):
            rt.confirm_story_ending_plot(ended_event)
        self.assertEqual(ended_event, premature)

        won, identity = driver.enter_and_win_battle(703, step_gain=15)
        bad = deepcopy(won)
        bad['battle_victory']['identity']['map_id'] += 1
        bad_before = deepcopy(bad)
        with self.assertRaises(ValueError):
            rt.finish_story_final_boss(bad, 15, collection=driver.collection_set)
        self.assertEqual(bad, bad_before)
        finished = StoryRunDriver.cold_equivalent(
            rt.finish_story_final_boss, won, 15, collection=driver.collection_set)
        driver.preflight(rt.final_boss_notifications(finished, before=won))
        self.assertEqual(finished['phase'], 'ending_plot')
        self.assertEqual(finished['final_battle']['identity'], won['battle_victory']['identity'])
        snap_finished = deepcopy(finished)
        with self.assertRaises(ValueError):
            rt.finish_story_final_boss(finished, 15, collection=driver.collection_set)
        self.assertEqual(finished, snap_finished)

        bad_plot = deepcopy(finished)
        bad_plot['ending_id'] = 1 if ending_id != 1 else 2
        bad_plot_before = deepcopy(bad_plot)
        with self.assertRaises(ValueError):
            rt.confirm_story_ending_plot(bad_plot)
        self.assertEqual(bad_plot, bad_plot_before)

        ready = StoryRunDriver.cold_equivalent(rt.confirm_story_ending_plot, finished)
        driver.preflight(rt.ending_next_notifications(ready))
        self.assertEqual(driver.codec.encode('p88_pb.sc_88217', {'id': ending_id, 'state': 1})[:1], b'\x08')
        meta = deepcopy(driver.metadata)
        meta['active'] = ready
        meta_before = deepcopy(meta)
        with self.assertRaises(ValueError):
            rt.prepare_story_settlement(meta, 1700003000, self._illustrated_collection(driver),
                                        driver.new_collection, 2)
        self.assertEqual(meta, meta_before)
        settled, report, effect = StoryRunDriver.cold_equivalent(
            rt.prepare_story_settlement, meta, 1700003000,
            self._illustrated_collection(driver), driver.new_collection, 1)
        driver.preflight([(88307, report)])
        self.assertIsNone(settled['active'])
        self.assertEqual(effect['ending_id'], ending_id)
        self.assertEqual(effect['receipt_identity'], {'save_id': ready['save_id'], 'run_id': ready['run_id']})
        ending_list = next(row['item_list'] for row in report['collection_list'] if row['type'] == 5)
        self.assertIn(ending_id, ending_list)
        if ending_id != 1:
            with self.assertRaises(ValueError):
                rt.prepare_default_settlement(meta, 1700003000, self._illustrated_collection(driver),
                                              driver.new_collection, 1)

    def test_watch_cloud_bridge_unlocks_ending2_and_settles(self):
        driver = self._driver_at_floor2_story()
        driver.resolve_story_event(403, [600201, 600211])
        self.assertIn(1330001, driver.state['other_items'])
        self.assertIn(1330002, driver.state['other_items'])
        self._finish_floor2(driver)
        self._advance_and_finish_floor3_before_ending(driver)
        self._finish_ending(driver, 2, 600102)

    def test_watch_relay_return_unlocks_ending3_and_restores_main_wire_map(self):
        driver = self._driver_at_floor2_story()
        rooms_before_story = driver.state['room_passed_count']
        driver.resolve_story_event(403, [600202, 600221])
        relay_id = driver.state['nodes'][0]['node_id']
        self.assertTrue(driver.state['hidden'])
        self.assertEqual(driver.state['map_id'], 3)
        self.assertEqual(driver.state['nodes'], [dict(node_id=relay_id, col=1, row=3, node_type=8,
                                                       state=0, param=60030, next_id_list=[])])
        self.assertEqual(next(n for n in driver.state['other_nodes'] if n['node_id'] == 403)['state'], 3)
        main_before = deepcopy(driver.state['other_nodes'])
        relay_frame_start = len(driver.raw_frames)
        driver.resolve_story_event(relay_id, [600301, 600401, 600411, 600421])
        self.assertFalse(driver.state['hidden'])
        self.assertEqual(driver.state['floor_state'], 0)
        self.assertEqual(driver.state['nodes'], main_before)
        self.assertEqual(driver.state['nodes'][3]['state'], 3)
        self.assertEqual(driver.state['other_nodes'][0]['state'], 3)
        self.assertEqual(driver.state['room_passed_count'], rooms_before_story + 2)
        self.assertIn(1330003, driver.state['other_items'])
        island_frames = driver.raw_frames[relay_frame_start:]
        self.assertNotIn((88221, {'sign': 1}), island_frames)
        map_frames = [body for command, body in driver.raw_frames if command == 88003]
        self.assertTrue(any(body['second_map_info'] and
                            any(node['node_id'] == 403 for node in body['map_info']) and
                            body['second_map_info'][0]['node_id'] == relay_id for body in map_frames))
        self._finish_floor2(driver)
        self._advance_and_finish_floor3_before_ending(driver)
        self._finish_ending(driver, 3, 600103)

    def test_ending6_reachable_from_real_story_room_gains(self):
        driver = self._driver_at_floor2_story()
        driver.resolve_story_event(403, [600202, 600221])
        relay_id = driver.state['nodes'][0]['node_id']
        driver.resolve_story_event(relay_id, [600301, 600401, 600411, 600421])
        self._finish_floor2(driver)
        self._advance_and_finish_floor3_before_ending(driver)
        self._finish_ending(driver, 6, 600104)

    def test_story_rooms_preserve_1200002_until_next_type7_event(self):
        driver = self._driver_at_floor2_story(mechanism_before_story=True)
        self.assertIn('1200002', driver.state['mechanisms'])

        def assert_story_open_keeps_next_choice_mechanism(state, effect):
            self.assertIn('1200002', state['mechanisms'])
            self.assertEqual(state['pending']['queue'], [])
            self.assertEqual(effect['event_id'], state['pending']['payload']['event_id'])

        driver.resolve_story_event(403, [600202, 600221],
                                   on_open=assert_story_open_keeps_next_choice_mechanism)
        self.assertIn('1200002', driver.state['mechanisms'])
        relay_id = driver.state['nodes'][0]['node_id']
        driver.resolve_story_event(relay_id, [600301, 600401, 600411, 600421],
                                   on_open=assert_story_open_keeps_next_choice_mechanism)
        self.assertIn('1200002', driver.state['mechanisms'])
        self.assertEqual(driver.open_nodes(), [502, 504])

        driver.resolve_choice_room(502, 100802, finish_gain=15)
        self.assertNotIn('1200002', driver.state['mechanisms'])

    def test_story_map_validators_reject_bool_fields_and_unhashable_ids(self):
        driver = self._driver_at_floor2_story()
        main_cases = (
            lambda state: state['nodes'][0].__setitem__('col', True),
            lambda state: state['nodes'][0].__setitem__('row', True),
            lambda state: state['nodes'][0].__setitem__('node_type', True),
            lambda state: state['nodes'][0].__setitem__('state', True),
            lambda state: state['nodes'][0].__setitem__('param', True),
            lambda state: state['nodes'][0].__setitem__('next_id_list', [True]),
        )
        for mutate in main_cases:
            bad = deepcopy(driver.state)
            mutate(bad)
            before = deepcopy(bad)
            with self.assertRaises(ValueError):
                rt.open_story_event(bad, 403, cross_run_context=_zero_cross_run_context())
            self.assertEqual(bad, before)

        invalid_ids = deepcopy(driver.state)
        invalid_ids['nodes'][0]['node_id'] = []
        invalid_ids_before = deepcopy(invalid_ids)
        self.assertFalse(rt._story_maps_valid(invalid_ids))
        self.assertEqual(invalid_ids, invalid_ids_before)

        driver.resolve_story_event(403, [600202, 600221])
        relay_id = driver.state['nodes'][0]['node_id']
        relay_cases = (
            lambda state: state['nodes'][0].__setitem__('col', True),
            lambda state: state['nodes'][0].__setitem__('row', True),
            lambda state: state['nodes'][0].__setitem__('node_type', True),
            lambda state: state['nodes'][0].__setitem__('state', True),
            lambda state: state['nodes'][0].__setitem__('param', True),
            lambda state: state['nodes'][0].__setitem__('node_id', []),
            lambda state: state['nodes'][0].__setitem__('next_id_list', [True]),
        )
        for mutate in relay_cases:
            bad = deepcopy(driver.state)
            mutate(bad)
            before = deepcopy(bad)
            with self.assertRaises(ValueError):
                rt.open_story_event(bad, relay_id, cross_run_context=_zero_cross_run_context())
            self.assertEqual(bad, before)

    def test_story_switch_guards_and_default_ending_boundary(self):
        driver = self._driver_at_floor2_story()
        premature = deepcopy(driver.state)
        with self.assertRaises(ValueError):
            rt.switch_story_map(driver.state, 2)
        self.assertEqual(driver.state, premature)
        driver.resolve_story_event(403, [600202, 600221], cold_switch=False, switch_on_signal=False)
        marker_state = deepcopy(driver.state)
        marker = marker_state['map_switch']
        self.assertEqual(marker['sign'], 2)
        for invalid_sign in (1, 3):
            snapshot = deepcopy(marker_state)
            with self.assertRaises(ValueError):
                rt.switch_story_map(marker_state, invalid_sign)
            self.assertEqual(marker_state, snapshot)

        stale = deepcopy(marker_state)
        stale['map_id'] += 1
        stale_before = deepcopy(stale)
        with self.assertRaises(ValueError):
            rt.switch_story_map(stale, 2)
        self.assertEqual(stale, stale_before)

        # Synthetic owner-bound pending popup used only to exercise the no-switch guard.
        blocked = deepcopy(marker_state)
        blocked['pending'] = dict(
            run_id=blocked['run_id'], floor=blocked['floor'], hidden=blocked['hidden'],
            map_id=blocked['map_id'], node_id=blocked['map_switch']['source_node_id'],
            kind='mechanism', revision=blocked['next_pending_revision'],
            payload={'candidates': [1200001, 1200002, 1200003], 'new_flags': [1, 1, 1], 'step_gain': 15},
            queue=[])
        blocked['node_id'] = blocked['map_switch']['source_node_id']
        next(node for node in blocked['nodes'] if node['node_id'] == blocked['node_id'])['state'] = 1
        rt.validate_pending(blocked)
        blocked_before = deepcopy(blocked)
        with self.assertRaises(ValueError):
            rt.switch_story_map(blocked, 2)
        self.assertEqual(blocked, blocked_before)

        blocked_reward = deepcopy(marker_state)
        blocked_reward['node_id'] = blocked_reward['map_switch']['source_node_id']
        next(node for node in blocked_reward['nodes'] if node['node_id'] == blocked_reward['node_id'])['state'] = 1
        blocked_reward['pending'] = dict(
            run_id=blocked_reward['run_id'], floor=blocked_reward['floor'], hidden=blocked_reward['hidden'],
            map_id=blocked_reward['map_id'], node_id=blocked_reward['node_id'], kind='reward',
            revision=blocked_reward['next_pending_revision'],
            payload={'candidates': [1310001], 'new_flags': [0], 'reward_type': 'relic',
                     'step_gain': 15, 'drop_type': 1},
            queue=[])
        blocked_reward['next_pending_revision'] += 1
        rt.validate_pending(blocked_reward)
        blocked_reward_before = deepcopy(blocked_reward)
        with self.assertRaises(ValueError):
            rt.switch_story_map(blocked_reward, 2)
        self.assertEqual(blocked_reward, blocked_reward_before)

        # Default event semantics stay closed for relay actions and non-default endings.
        with self.assertRaises(ValueError):
            ev.validate_option_semantics(600221)
        with self.assertRaises(ValueError):
            ev.validate_option_semantics(600102)
        with self.assertRaises(ValueError):
            ev.execute_option_effects(deepcopy(marker_state), 600221)

        switched = driver.switch_story_map(2, cold=True)
        self.assertTrue(switched['hidden'])
        self.assertEqual(switched['map_id'], marker_state['map_id'] + 1)
        self.assertIsNone(switched['map_switch'])
        switched_snapshot = deepcopy(switched)
        with self.assertRaises(ValueError):
            rt.switch_story_map(switched, 2)
        self.assertEqual(switched, switched_snapshot)
        self.assertEqual(driver.codec.encode('p88_pb.cs_88008', {'sign': 2})[:1], b'\x08')


if __name__ == '__main__':
    unittest.main()
