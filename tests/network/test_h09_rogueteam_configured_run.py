"""Configured RogueTeam starts, real difficulty endings, and the A-package consumers."""
from copy import deepcopy
import hashlib
import unittest
from unittest.mock import patch

from v5_server.business import h09_rogueteam as rt
from v5_server.business import h09_rogueteam_events as ev
from v5_server.business import h09_rogueteam_heroes as hero_rules
from v5_server.business import h09_rogueteam_outside as outside
from v5_server.business import h09_rogueteam_pool301 as p301
from v5_server.business import h09_rogueteam_progression as progression
from v5_server.business.h09_rogueteam_rules import CLIENT_AFFIX_ITEMS, ITEMS, SHOP
from v5_server.network.codec import Codec
from tests.network import test_h09_rogueteam_natural_run as natural
from tests.network import test_h09_rogueteam_story_routes as story_routes


def _tech_closure(targets):
    result = set()

    def add(node_id):
        if node_id in result:
            return
        for parent in progression.DATA['skill_tree'][str(node_id)]['pre_nodes']:
            add(parent)
        result.add(node_id)

    for target in targets:
        add(target)
    return sorted(result)


def _metadata(unlocked=()):
    return {'_next_run': 21, 'active': None, 'unlocked_tech': list(unlocked), 'single_cast_max': 0}


def _default_floor(overrides=None):
    return rt.floor_intent(1, natural._build_floor_choices(1, overrides=overrides or {}))


def _start_configured(*, unlocked=(), difficulty=1, maximum=1, heroes=None, affixes=()):
    hero_rows = heroes or [{'hero_id': 1001, 'temp_id': 0, 'hp_ratio': 10000}]
    owned = set(natural._OWNED_HEROES)
    meta = _metadata(unlocked)
    started = rt.start_configured_run(
        meta, natural._SAVE_ID, hero_rows, owned, _default_floor(), started_at=1700001000,
        difficulty=difficulty, maximum_difficulty=maximum, optional_affix_ids=affixes)
    return meta, started


class _ConfiguredStoryDriver(story_routes.StoryRunDriver):
    configured_difficulty = 2
    configured_maximum = 2
    configured_tech = ()

    def start(self, floor1_overrides, *, started_at=1700001000):
        self.raw_frames = []
        floor = rt.floor_intent(1, natural._build_floor_choices(1, overrides=floor1_overrides))
        roster = [{'hero_id': row['hero_id'], 'temp_id': row['temp_id'], 'hp_ratio': 10000}
                  for row in self._heroes]
        metadata = deepcopy(self.metadata)
        metadata['unlocked_tech'] = list(self.configured_tech)
        self.metadata = rt.start_configured_run(
            metadata, natural._SAVE_ID, roster, natural._OWNED_HEROES, floor,
            started_at=started_at, difficulty=self.configured_difficulty,
            maximum_difficulty=self.configured_maximum)
        self.preflight(rt.initialization_notifications(self.metadata))
        return self.state


class ConfiguredRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(natural._SCHEMA_PATH, 'rb') as stream:
            payload = stream.read()
        cls.codec = Codec(payload, hashlib.sha256(payload).hexdigest())

    def _preflight(self, frames):
        checked = rt.preflight_frames(self.codec, frames, 1)
        self.assertEqual(len(checked), len(frames))
        return checked

    def test_no_tech_default_configuration_keeps_legacy_state_shape(self):
        floor = _default_floor()
        metadata = _metadata()
        default = rt.start_default_run(
            metadata, natural._SAVE_ID, [{'hero_id': 1001, 'temp_id': 0}],
            natural._OWNED_HEROES, floor, started_at=1700001000)
        configured = rt.start_configured_run(
            metadata, natural._SAVE_ID,
            [{'hero_id': 1001, 'temp_id': 0, 'hp_ratio': 10000}], natural._OWNED_HEROES,
            floor, started_at=1700001000, difficulty=1, maximum_difficulty=1)
        self.assertEqual(configured, default)
        self.assertNotIn('run_config', configured['active'])
        self.assertTrue(rt._basic_state_valid(configured['active']))

        with_max = dict(metadata, single_cast_max=42)
        default_hi = rt.start_default_run(
            with_max, natural._SAVE_ID, [{'hero_id': 1001, 'temp_id': 0}],
            natural._OWNED_HEROES, floor, started_at=1700001000)
        unforced_hi = rt.start_configured_run(
            with_max, natural._SAVE_ID,
            [{'hero_id': 1001, 'temp_id': 0, 'hp_ratio': 10000}], natural._OWNED_HEROES,
            floor, started_at=1700001000, difficulty=1, maximum_difficulty=1,
            force_configured=False)
        self.assertEqual(unforced_hi, default_hi)
        self.assertEqual(unforced_hi['active']['single_cast_max'], 42)
        forced = rt.start_configured_run(
            with_max, natural._SAVE_ID,
            [{'hero_id': 1001, 'temp_id': 0, 'hp_ratio': 10000}], natural._OWNED_HEROES,
            floor, started_at=1700001000, difficulty=1, maximum_difficulty=1,
            force_configured=True)
        self.assertEqual(forced['single_cast_max'], 42)
        self.assertEqual(forced['active']['single_cast_max'], 0)
        self.assertIn('run_config', forced['active'])

    def test_all_four_trial_references_start_without_permanent_grants(self):
        floor = _default_floor()
        before = _metadata()
        for standard_id, hero_id in sorted(hero_rules.TRIAL_STANDARD_TO_HERO.items()):
            roster = [{'hero_id': hero_id, 'temp_id': standard_id, 'hp_ratio': 3000}]
            result = rt.start_configured_run(
                before, natural._SAVE_ID, roster, natural._OWNED_HEROES, floor,
                started_at=1700001000, difficulty=1, maximum_difficulty=1)
            self.assertEqual(result['active']['heroes'], [
                {'hero_id': hero_id, 'temp_id': standard_id, 'hp_ratio': 10000}])
            self.assertEqual(set(result) - {'active', '_next_run'}, set(before) - {'active', '_next_run'})
        self.assertEqual(before, _metadata())

    def test_first_six_legal_techs_freeze_into_run_configuration(self):
        tech = _tech_closure((10201, 10202, 10203))
        self.assertEqual(tech, [10101, 10102, 10103, 10201, 10202, 10203])
        _meta, started = _start_configured(unlocked=tech, difficulty=2, maximum=4)
        state = started['active']
        self.assertTrue(rt._basic_state_valid(state))
        self.assertEqual(state['unlocked_tech'], tech)
        self.assertEqual(state['run_config']['unlocked_tech'], tech)
        self.assertEqual(state['run_config']['difficulty'], 2)
        self.assertTrue(all(effect['source_type'] == 1 and effect['source_id'] in tech
                            for effect in state['effects']))
        self.assertIn(101021, {effect['effect_id'] for effect in state['effects']})
        self.assertEqual(state['attrs'][13], 2)
        self.assertEqual(state['attrs'][4], 0)
        self.assertEqual(state['attrs'][18], int(state['run_config']['attrs']['18']))
        injected = deepcopy(state)
        injected['effects'].append({'effect_id': 999999, 'source_type': 1, 'source_id': 10101,
                                    'calc_value': 0, 'moment_time': 0, 'left_time': 999999,
                                    'trigger_cd': 0})
        self.assertFalse(rt._basic_state_valid(injected))
        later = deepcopy(started)
        later['unlocked_tech'] = _tech_closure((10201, 10202, 10203)) + [10399]
        self.assertTrue(rt._basic_state_valid(later['active']))
        self.assertEqual(later['active']['unlocked_tech'], tech)

    def test_recruitment_keeps_initial_hero_count_frozen_through_cold_ending(self):
        tech = _tech_closure((10201, 10202, 10203))
        standard_id, trial_hero_id = next(iter(sorted(hero_rules.TRIAL_STANDARD_TO_HERO.items())))
        driver = _ConfiguredStoryDriver(self.codec, seed=20261114, heroes=())
        driver.configured_tech = tuple(tech)
        driver._heroes = [
            {'hero_id': trial_hero_id, 'temp_id': standard_id},
            {'hero_id': 1001, 'temp_id': 0},
        ]
        floor1 = {
            302: {'node_type': 6, 'param': 50010},
            401: {'node_type': 1, 'param': rt.FLOOR_ROOMS['1001']['params'][0]},
            502: {'node_type': 7, 'param': 10010},
        }
        driver.start(floor1)
        state = driver.state
        self.assertTrue(rt._basic_state_valid(state))
        self.assertEqual(state['run_config']['attrs']['3'], 2)
        self.assertEqual([(row['hero_id'], row['temp_id']) for row in state['heroes']],
                         [(trial_hero_id, standard_id), (1001, 0)])

        driver.enter_and_win_battle(102, step_gain=10)
        driver.enter_and_win_battle(203, step_gain=10)
        opened, _effect, frames = rt.open_rest_event(driver.state, 302)
        driver.preflight(frames)
        selected, _effect, frames = rt.choose_rest_event(
            opened, opened['pending']['revision'], 500101,
            recruit_candidates=[1003, 1004], recruit_step_gain=10)
        driver.preflight(frames)
        joined, recruit_effect, frames = rt.recruit_rest_heroes(
            selected, selected['pending']['revision'], [1003])
        driver.preflight(frames)
        self.assertEqual(recruit_effect['recruited'], [1003])
        self.assertEqual(joined['effect_runtime']['recruited_count'], 1)
        self.assertEqual(joined['run_config']['attrs']['3'], 2)
        self.assertEqual([(row['hero_id'], row['temp_id']) for row in joined['heroes']],
                         [(trial_hero_id, standard_id), (1001, 0), (1003, 0)])
        self.assertTrue(rt._basic_state_valid(joined))

        rest_event_id = joined['pending']['payload']['event_id']
        self.assertEqual(rest_event_id, 50011)
        options = joined['pending']['payload']['options']
        upgrade_option = 500112 if (500112 in options and ev.evaluate_option(joined, 500112) is True) else options[-1]
        intent = ev.build_event_intent(joined, upgrade_option, rng=driver.rng)
        upgraded, _effect, frames = rt.choose_rest_event(
            joined, joined['pending']['revision'], upgrade_option, event_intent=intent)
        driver.preflight(frames)
        finished_rest, _effect, frames = rt.choose_rest_event(
            upgraded, upgraded['pending']['revision'], 0, finish_gain=10)
        driver.preflight(frames)
        self.assertTrue(rt._basic_state_valid(finished_rest))

        # A detached JSON cold copy retains its initial count and validates
        # initialization and the following battle's explicit mixed team.
        cold = natural._json_cold_roundtrip(finished_rest)
        self.assertTrue(rt._basic_state_valid(cold))
        cold_snapshot = rt.initialization_notifications({'active': cold})
        live_snapshot = rt.initialization_notifications({'active': finished_rest})
        self.assertEqual(cold_snapshot, live_snapshot)
        driver.preflight(cold_snapshot)
        team = [{'hero_id': trial_hero_id, 'temp_id': standard_id},
                {'hero_id': 1003, 'temp_id': 0}]
        cold_selected = rt.select_battle_node(cold, 401)
        live_selected = rt.select_battle_node(deepcopy(finished_rest), 401)
        self.assertEqual(cold_selected, live_selected)
        cold_attempt = rt.prepare_battle(
            cold_selected, battle_type=78, destination=401, battle_times=1,
            bid=30001, attempt=cold_selected['next_attempt'], team=team)
        live_attempt = rt.prepare_battle(
            live_selected, battle_type=78, destination=401, battle_times=1,
            bid=30001, attempt=live_selected['next_attempt'], team=team)
        self.assertEqual(cold_attempt, live_attempt)
        self.assertEqual(cold_attempt[1]['team'], team)
        driver.state = cold

        # The frozen initial prefix and counted ordinary recruit are structural
        # invariants; neither can be reclassified to manufacture a valid run.
        for mutate in (
                lambda value: value['effect_runtime'].__setitem__('recruited_count', 0),
                lambda value: value['heroes'].pop(),
                lambda value: value['heroes'][-1].__setitem__('temp_id', standard_id),
                lambda value: value['heroes'][0].__setitem__('hero_id', 1)):
            invalid = deepcopy(cold)
            mutate(invalid)
            before = deepcopy(invalid)
            self.assertFalse(rt._basic_state_valid(invalid))
            self.assertEqual(invalid, before)

        # Continue through the real configured Ending 1 route and settlement.
        driver.enter_and_win_battle(401, step_gain=10)
        driver.resolve_choice_event(502, [100101], finish_gain=10)
        driver.visit_shop(603, step_gain=10, buy_indices=())
        driver.enter_and_win_battle(703, step_gain=10)
        driver.advance_to_next_floor(2, {302: {'node_type': 7, 'param': 10080},
                                         502: {'node_type': 7, 'param': 10080}})
        driver.enter_and_win_battle(102, step_gain=10,
                                    mechanism_choices=driver.available_mechanism_choices())
        driver.enter_and_win_battle(203, step_gain=10,
                                    mechanism_choices=driver.available_mechanism_choices())
        driver.resolve_choice_room(302, 100802, finish_gain=15)
        self.assertTrue(rt._basic_state_valid(driver.state),
                        (len(driver.state['heroes']), driver.state['run_config']['attrs']['3'],
                         driver.state.get('effect_runtime')))
        driver.resolve_story_event(403, [600201, 600211])
        self.assertEqual([row for row in driver.state['effects'] if row['source_type'] == 1],
                         driver.state['run_config']['effects'])
        route = story_routes.RogueStoryRoutesTests()
        route.codec = self.codec
        route._finish_floor2(driver)
        route._advance_and_finish_floor3_before_ending(driver)
        ended = driver.resolve_story_event(603, [600101])
        self.assertEqual(ended['ending_id'], 1)
        won, identity = driver.enter_and_win_battle(703, step_gain=15)
        self.assertTrue(won['battle_victory']['victory'])
        self.assertEqual(won['battle_victory']['identity'], identity)
        finished = rt.finish_configured_final_boss(
            won, 15, collection=driver.collection_set)
        driver.preflight(rt.final_boss_notifications(finished, before=won))
        ready = rt.confirm_configured_ending_plot(finished)
        driver.preflight(rt.ending_next_notifications(ready))
        metadata = deepcopy(driver.metadata)
        metadata['active'] = ready
        settled, report, effect = rt.prepare_configured_story_settlement(
            metadata, 1700003000, route._illustrated_collection(driver), driver.new_collection, 2)
        self.assertIsNone(settled['active'])
        self.assertEqual(effect['ending_id'], 1)
        driver.preflight([(88307, report)])

    def test_difficulty_affix_prerequisite_and_unsupported_tech_boundaries(self):
        with self.assertRaisesRegex(ValueError, 'rogue-start-config-invalid'):
            _start_configured(difficulty=2, maximum=1)
        with self.assertRaisesRegex(ValueError, 'rogue-start-config-invalid'):
            _start_configured(difficulty=5, maximum=5)
        with self.assertRaisesRegex(ValueError, 'rogue-start-config-invalid'):
            _start_configured(difficulty=3, maximum=4, affixes=[800000])
        with self.assertRaisesRegex(ValueError, 'rogue-start-config-invalid'):
            _start_configured(difficulty=4, maximum=4, affixes=[800000, 800000])
        for missing_prereq in (10399, 10503, 10699, 10803, 11103):
            with self.assertRaisesRegex(ValueError, 'rogue-start-tech-prerequisite-invalid'):
                _start_configured(unlocked=[missing_prereq])
        started_10399 = _start_configured(unlocked=_tech_closure((10399,)))[1]['active']
        self.assertEqual(started_10399['attrs'][29], 1)
        self.assertEqual(started_10399['attrs'][28], 0)
        self.assertNotIn('exempted_nodes', started_10399)
        started_10699 = _start_configured(unlocked=_tech_closure((10699,)))[1]['active']
        self.assertEqual(started_10699['attrs'][28], 2)
        self.assertEqual(started_10699['exempted_nodes'], [])
        started_10803 = _start_configured(unlocked=_tech_closure((10803,)))[1]['active']
        self.assertEqual(started_10803['attrs'][28], 2)
        self.assertEqual(started_10803['attrs'][12], 4)
        all_28 = sorted(int(k) for k in progression.DATA['skill_tree'])
        self.assertEqual(len(all_28), 28)
        started_all = _start_configured(unlocked=all_28)[1]['active']
        self.assertEqual(started_all['attrs'][28], 2)
        self.assertEqual(started_all['attrs'][29], 1)
        self.assertEqual(started_all['attrs'][13], 4)
        self.assertEqual(started_all['attrs'][12], 4)
        self.assertEqual(started_all['exempted_nodes'], [])
        legacy_11_tech = [10101, 10102, 10103, 10201, 10202, 10203, 10399, 10401, 10403, 10501, 10503]
        self.assertEqual(len(legacy_11_tech), 11)
        started_11 = _start_configured(unlocked=legacy_11_tech)[1]['active']
        self.assertEqual(started_11['unlocked_tech'], legacy_11_tech)
        self.assertEqual(started_11['attrs'][29], 1)
        self.assertEqual(started_11['attrs'][13], 4)
        self.assertEqual(started_11['attrs'][28], 0)

    def test_difficulty_four_affix_config_is_frozen_and_codec_valid(self):
        _meta, started = _start_configured(difficulty=4, maximum=4, affixes=[800000, 800001])
        state = started['active']
        config = state['run_config']
        self.assertEqual(config['difficulty'], 4)
        self.assertEqual(config['maximum_difficulty'], 4)
        self.assertEqual(config['optional_affix_ids'], [800000, 800001])
        self.assertEqual(state['attrs'][4], 0)
        self.assertEqual(state['attrs'][18], 0)
        self.assertEqual(state['effects'], [])
        self.assertTrue(rt._basic_state_valid(state))
        first = rt.initialization_notifications(started)[0]
        self.assertEqual(first[0], 88001)
        self.assertEqual(first[1]['affix_list'], [800000, 800001])
        self._preflight(first and [first])
        for effect in config['effects']:
            self.assertEqual(effect['source_type'], 1)

        cold = natural._json_cold_roundtrip(state)
        self.assertTrue(rt._run_configuration_state_valid(cold))
        tampered = deepcopy(state)
        tampered['run_config']['score_rate'] += 1
        before = deepcopy(tampered)
        self.assertFalse(rt._basic_state_valid(tampered))
        with self.assertRaises(ValueError):
            rt.initialization_notifications({'active': tampered})
        self.assertEqual(tampered, before)

    def test_shop_slot_math_isolated_until_10399_10699_consumers_are_ready(self):
        # These fixtures exercise only the shared 2/4 layout validator. They are
        # intentionally not accepted run configurations: the real prerequisites
        # for 10503 and 10803 pass through deferred 10399/10699 consumers.
        cases = [([], 2, 2), ([10503], 4, 2), ([10803], 2, 4), ([10503, 10803], 4, 4)]
        for tech, treasure_count, relic_count in cases:
            state = {'unlocked_tech': list(tech)}
            self.assertEqual(rt._shop_slot_counts(state), (treasure_count, relic_count))
            choices = list(SHOP['treasures'][:treasure_count]) + list(SHOP['relics'][:relic_count])
            offers = []
            for index, item_id in enumerate(choices, 1):
                rare = (rt._treasure_rarity(item_id) if index <= treasure_count
                        else (ITEMS[str(item_id)]['sub_type'] or 1))
                offers.append({'index': index, 'id': item_id, 'sold': False, 'rare': rare,
                               'discount': 100, 'is_new': 1})
            payload = {'offers': offers, 'step_gain': 15, 'refresh_allowed': False,
                       'refresh_cost': 0, 'balance': 100, 'discount_acquisition': 0}
            self.assertTrue(rt._shop_payload_valid(payload, state=state))
            bad = deepcopy(payload)
            bad['offers'][treasure_count - 1]['id'] = SHOP['relics'][0]
            self.assertFalse(rt._shop_payload_valid(bad, state=state))

    def _run_five_room_11103(self, driver_type):
        # Isolated reducer fixture only. 11103's real prerequisite chain passes
        # through deferred 10399/10699, so this is not a configured run.
        program_id = next(int(key) for key in sorted(CLIENT_AFFIX_ITEMS, key=int)
                          if ITEMS[key]['sub_type'] == 1)
        rare = 1 if driver_type == 'rare1' else 2
        state = {'floor': 1, 'hidden': False, 'unlocked_tech': [11103],
                 'treasures': [{'id': program_id, 'rare': rare}],
                 'other_items': [], 'effects': [], 'effect_runtime': None}
        all_updates = []
        for completed in range(1, 6):
            state['room_passed_count'] = completed
            _adds, _items, updates, _heroes = p301.apply_room_finish_effects(
                state, 100 + completed, 1, prior_owned=set(), collection=frozenset())
            all_updates.extend(updates)
        if all_updates:
            packets = [(88021, {'item_list': [{'opt': 3,
                                               'treasure_list': [{'id': update['id'], 'rare': update['rare']}],
                                               'other_list': []} for update in all_updates]}),
                       (88205, {'update_list': all_updates})]
            self._preflight(packets)
        return state, program_id, all_updates

    def test_11103_reducer_upgrades_first_rare_one_program_every_five_room_fixture(self):
        state, program_id, updates = self._run_five_room_11103('rare1')
        row = next(row for row in state['treasures'] if row['id'] == program_id)
        self.assertEqual(row['rare'], 2)
        self.assertEqual(state['room_passed_count'], 5)
        self.assertEqual(len(state['effect_runtime']['completed_nodes']), 5)
        self.assertEqual(updates, [{'operate': 3, 'id': program_id, 'is_new': 0,
                                    'rare': 2, 'source_rare': 1,
                                    'source_type': 0, 'source_item_id': 0}])
        repeated = deepcopy(state)
        prior_rows = deepcopy(repeated['treasures'])
        result = p301.apply_room_finish_effects(
            repeated, 105, 1, prior_owned=set(repeated['other_items']), collection=frozenset())
        self.assertEqual(result[:3], ([], [], []))
        self.assertEqual(repeated['treasures'], prior_rows)

    def test_11103_has_no_reward_without_rare_one_program(self):
        state, _program, updates = self._run_five_room_11103('rare2')
        self.assertEqual(state['room_passed_count'], 5)
        self.assertEqual(state['treasures'][0]['rare'], 2)
        self.assertEqual(updates, [])

    def test_11103_precedes_1310022_when_both_fire_on_one_completion(self):
        programs = [int(key) for key in sorted(CLIENT_AFFIX_ITEMS, key=int)
                    if ITEMS[key]['sub_type'] == 1][:2]
        state = {'floor': 1, 'hidden': False, 'unlocked_tech': [11103],
                 'treasures': [{'id': item, 'rare': 1} for item in programs],
                 'other_items': [], 'effects': [], 'effect_runtime': None,
                 'attrs': {6: 100, 19: 1000, 24: 0, 26: 0}}
        p301.apply_relic_acquisition(state, 1310022, frozenset())
        state['room_passed_count'] = 15
        p301.ensure_runtime(state)['counters']['13100222'] = {'moment_time': 14, 'calc_value': 0}
        prior = deepcopy(state)
        _, item_rows, operations, _ = p301.apply_room_finish_effects(
            state, 502, 1, prior_owned={1310022}, collection=frozenset(),
            finish_intent={'upgrade_target': programs[0]})
        self.assertEqual(item_rows[0]['treasure_list'][0], {'id': programs[0], 'rare': 2})
        self.assertEqual(item_rows[1]['treasure_list'][0], {'id': programs[0], 'rare': 3})
        self.assertEqual([(row['source_type'], row['source_item_id'], row['source_rare'], row['rare'])
                          for row in operations], [(0, 0, 1, 2), (1, 1310022, 2, 3)])
        self.assertEqual(prior['treasures'][0]['rare'], 1)

    def test_configured_ending_two_needs_real_victory_and_scales_settlement(self):
        route = story_routes.RogueStoryRoutesTests()
        route.codec = self.codec
        with patch.object(story_routes, 'StoryRunDriver', _ConfiguredStoryDriver):
            driver = route._driver_at_floor2_story()
            driver.resolve_story_event(403, [600201, 600211])
            route._finish_floor2(driver)
            route._advance_and_finish_floor3_before_ending(driver)

            opened = driver.resolve_story_event(603, [600102])
            self.assertEqual(opened['ending_id'], 2)
            self.assertEqual(opened['difficulty'], 2)
            self.assertEqual(next(node['param'] for node in opened['nodes'] if node['node_id'] == 703), 4103302)
            won, identity = driver.enter_and_win_battle(703, step_gain=15)
            self.assertTrue(won['battle_victory']['victory'])
            self.assertEqual(won['battle_victory']['identity'], identity)

            forged = deepcopy(won)
            forged['battle_victory']['identity']['map_id'] += 1
            before = deepcopy(forged)
            with self.assertRaises(ValueError):
                rt.finish_configured_final_boss(forged, 15, collection=driver.collection_set)
            self.assertEqual(forged, before)
            with self.assertRaises(ValueError):
                rt.finish_story_final_boss(won, 15, collection=driver.collection_set)

            finished = rt.finish_configured_final_boss(won, 15, collection=driver.collection_set)
            driver.preflight(rt.final_boss_notifications(finished, before=won))
            self.assertEqual(finished['phase'], 'ending_plot')
            self.assertEqual(finished['final_battle']['identity'], identity)
            self.assertEqual(finished['ending_id'], 2)
            self.assertEqual(rt.confirm_configured_ending_plot(finished),
                             rt.confirm_story_ending_plot(finished))
            with self.assertRaises(ValueError):
                rt.confirm_default_ending_plot(finished)

            ready = rt.confirm_configured_ending_plot(finished)
            driver.preflight(rt.ending_next_notifications(ready))
            meta = deepcopy(driver.metadata)
            meta['active'] = ready
            illustrated = route._illustrated_collection(driver)
            with self.assertRaises(ValueError):
                rt.prepare_story_settlement(meta, 1700003000, illustrated, driver.new_collection, 2)
            before = deepcopy(meta)
            settled, report, effect = rt.prepare_configured_story_settlement(
                meta, 1700003000, illustrated, driver.new_collection, 2)
            self.assertEqual(meta, before)
            self.assertIsNone(settled['active'])
            self.assertEqual(effect['ending_id'], 2)
            self.assertEqual(effect['max_difficulty'], 3)
            clean = [node for node in ready['nodes'] if node['state'] == 3]
            raw_score = (3000 + 100 * len(clean) + 100 * len(ready['treasures']) +
                         200 * sum(str(item).startswith('13') for item in ready['other_items']) +
                         100 * sum(str(item).startswith('12') for item in ready['other_items']) +
                         100 * sum(node['node_type'] == 1 for node in clean) +
                         150 * sum(node['node_type'] == 2 for node in clean) +
                         1000 * sum(node['node_type'] in (3, 4) for node in clean))
            score = raw_score * ready['run_config']['score_rate'] // 100
            kv = {entry['key']: entry['value'] for entry in report['end_info_list']}
            self.assertEqual(kv[100], raw_score)
            self.assertEqual(kv[101], score)
            self.assertEqual(effect['point_delta'], score)
            self.assertEqual(effect['wallet_rewards'], [{'id': 70, 'num': score * 6 // 1000},
                                                        {'id': 71, 'num': score // 1000}])
            self._preflight([(88307, report)])
            updated_outside = outside.record_settlement(
                outside.fresh_outside(natural._SAVE_ID), score,
                victory_difficulty=2, ending_id=2)
            self.assertEqual(updated_outside['difficulty_clears'], {'2': 1})
            self.assertNotIn('1', updated_outside['difficulty_clears'])


if __name__ == '__main__':
    unittest.main()
