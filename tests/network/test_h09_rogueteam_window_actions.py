"""Pure native RogueTeam claim/reroll/floor/plot action boundary tests."""
from copy import deepcopy
import random
import unittest
from unittest.mock import patch

from v5_server.business import (
    h09_rogueteam as engine,
    h09_rogueteam_pool301 as pool301,
    h09_rogueteam_random as random_rules,
    h09_rogueteam_window_actions as window_actions,
)
from tests.network import (
    test_h09_rogueteam_configured_run as configured,
    test_h09_rogueteam_deferred_choices as deferred,
    test_h09_rogueteam_natural_run as natural,
    test_h09_rogueteam_story_routes as story_routes,
)


def _cross_context():
    return natural._zero_cross_run_context()


def _configured_reward(*, node_type=1, unlocked_tech=(), attrs1=10,
                       owned_mechanisms=(), relic_ids=(), reset_points=None):
    node_id = 102 if node_type == 1 else 201
    stage = 4101101 if node_type == 1 else 4101201
    active = deferred._configure_active_floor1(
        unlocked_tech=unlocked_tech,
        open_node_id=node_id,
        node_type=node_type,
        node_param=stage,
        room_passed_count=4,
        attrs1=attrs1,
        attrs20=100,
    )
    if reset_points is not None:
        active['attrs'][7] = reset_points
    if owned_mechanisms:
        deferred._grant_mechanisms(active, owned_mechanisms)
    for item_id in relic_ids:
        pool301.apply_relic_acquisition(active, item_id, frozenset())

    selected = engine.select_battle_node(active, node_id)
    fighting, identity = engine.prepare_battle(
        selected, battle_type=78, destination=node_id, battle_times=1,
        bid=150000 + node_id, attempt=selected['next_attempt'])
    won, _, _ = engine.apply_battle_result(fighting, identity, 1, None)
    quality = 1 if node_type == 1 else 2
    domain = engine.configured_primary_drop_domain(
        won, branch='program', quality=quality)
    choices = domain['candidates'][:domain['count']]
    return engine.prepare_configured_battle_reward(
        won, {'branch': 'program', 'quality': quality}, choices, 10,
        frozenset(relic_ids) | frozenset(owned_mechanisms))


def _ack_frames(frames, command):
    return [frame for frame in frames if frame[0] == command]


def _cold_state(value):
    return natural._json_cold_roundtrip(value)


def _forbid_external_random(*_args, **_kwargs):
    raise AssertionError('replay must consume only its recorded Tape')


class RogueTeamWindowActionTests(unittest.TestCase):
    def test_exact_native_bodies_and_bool_rejection(self):
        valid = (
            ('claim', {'event_id': 1, 'param_arg': 1410101}),
            ('reroll', {'event_id': 1}),
            ('floor', {'sign': 3}),
            ('plot', {}),
        )
        for action, body in valid:
            with self.subTest(action=action):
                window_actions.validate_body(action, body)

        invalid = (
            ('claim', {'event_id': True, 'param_arg': 1}),
            ('claim', {'event_id': 1, 'param_arg': False}),
            ('claim', {'event_id': -1, 'param_arg': 1}),
            ('claim', {'event_id': 1, 'param_arg': 0x100000000}),
            ('claim', {'event_id': 1, 'param_arg': 1, 'extra': 0}),
            ('reroll', {'event_id': True}),
            ('reroll', {'event_id': 1, 'extra': 0}),
            ('floor', {'sign': True}),
            ('floor', {'sign': 0}),
            ('floor', {'sign': 4}),
            ('plot', {'unused': 0}),
            ('plot', []),
            ('unknown', {}),
        )
        for action, body in invalid:
            with self.subTest(action=action, body=body), self.assertRaises(ValueError):
                window_actions.validate_body(action, body)

    def test_source_less_legacy_claim_selects_id_or_one_based_index_and_rejects_stale_heads(self):
        driver = natural.NaturalRunDriver(natural._load_codec(), seed=141)
        driver.start({})
        selected = engine.select_battle_node(driver.state, 102)
        fighting, identity = engine.prepare_battle(
            selected, battle_type=78, destination=102, battle_times=1,
            bid=150102, attempt=selected['next_attempt'])
        won, _, _ = engine.apply_battle_result(fighting, identity, 1, None)
        choices = driver.sample_treasure_choices(1)
        window = engine.prepare_battle_treasure_reward(won, choices, 10, frozenset())
        self.assertNotIn('source', window['pending']['payload'])
        before = deepcopy(window)
        collection = frozenset()
        context = _cross_context()
        context_before = deepcopy(context)

        for param_arg, expected in ((choices[0], choices[0]), (1, choices[0])):
            tape = random_rules.Tape(rng=random.Random(1501))
            candidate, effect, frames = window_actions.apply(
                window, 'claim', {'event_id': 1, 'param_arg': param_arg},
                collection, context, tape)
            self.assertIn(expected, [row['id'] for row in candidate['treasures']])
            self.assertEqual(effect['collection_add'], expected)
            self.assertEqual(len(_ack_frames(frames, 88201)), 1)
            self.assertEqual(_ack_frames(frames, 88201)[0][1], {
                'result': 0, 'window_opt': candidate['pending'] is None,
            })
            self.assertEqual(tape.tokens, [])
            self.assertEqual((window, context), (before, context_before))

        invalid_tape = random_rules.Tape(rng=random.Random(1502))
        for bad_body in (
            {'event_id': 2, 'param_arg': choices[0]},
            {'event_id': 1, 'param_arg': 99999999},
        ):
            bad_state = deepcopy(window)
            bad_before = deepcopy(bad_state)
            with self.subTest(body=bad_body), self.assertRaises(ValueError):
                window_actions.apply(
                    bad_state, 'claim', bad_body, collection, context, invalid_tape)
            self.assertEqual(bad_state, bad_before)
            self.assertEqual(invalid_tape.tokens, [])

        wrong_owner = deepcopy(window)
        wrong_owner['pending']['map_id'] += 1
        owner_before = deepcopy(wrong_owner)
        with self.assertRaises(ValueError):
            window_actions.apply(
                wrong_owner, 'claim', {'event_id': 1, 'param_arg': choices[0]},
                collection, context, invalid_tape)
        self.assertEqual(wrong_owner, owner_before)
        self.assertEqual(invalid_tape.tokens, [])

        event_source = deferred._configure_active_floor1(
            open_node_id=302, node_type=7, node_param=10010)
        event_window, _, _ = engine.open_choice_event(
            event_source, 302, cross_run_context=context)
        event_before = deepcopy(event_window)
        with self.assertRaises(ValueError):
            window_actions.apply(
                event_window, 'claim', {'event_id': 1, 'param_arg': 1},
                collection, context, invalid_tape)
        self.assertEqual(event_window, event_before)
        self.assertEqual(invalid_tape.tokens, [])

    def test_configured_10399_and_1310017_followups_use_the_shared_real_domain(self):
        program_window = _configured_reward(unlocked_tech=(10399,))
        self.assertEqual(program_window['pending']['payload']['source'], 'primary')
        self.assertEqual(program_window['pending']['queue'][0]['payload']['source'], 'tech_10399')
        first_id = program_window['pending']['payload']['candidates'][0]
        live_tape = random_rules.Tape(rng=random.Random(1601))
        body = {'event_id': 1, 'param_arg': first_id}
        before = deepcopy(program_window)
        context = _cross_context()
        context_before = deepcopy(context)
        result = window_actions.apply(
            program_window, 'claim', body, frozenset(), context, live_tape)
        next_window, effect, frames = result
        self.assertEqual(next_window['pending']['payload']['source'], 'tech_10399')
        self.assertEqual(next_window['pending']['payload']['drop_type'], 2)
        self.assertEqual(next_window['pending']['payload']['reward_type'], 'treasure')
        self.assertEqual(len(next_window['pending']['payload']['candidates']), 3)
        self.assertTrue(set(next_window['pending']['payload']['candidates']) <=
                        set(engine.configured_program_candidates(next_window['treasures'])))
        self.assertEqual(len(_ack_frames(frames, 88201)), 1)
        self.assertEqual(program_window, before)
        self.assertEqual(context, context_before)

        replay = random_rules.Tape(tokens=live_tape.tokens)
        with patch.object(random_rules, 'SystemRandom', _forbid_external_random), \
                patch.object(random.Random, 'randrange', _forbid_external_random), \
                patch.object(random.Random, 'sample', _forbid_external_random), \
                patch.object(random.Random, 'randint', _forbid_external_random):
            cold_result = window_actions.apply(
                _cold_state(program_window), 'claim', deepcopy(body), frozenset(),
                deepcopy(context), replay)
        replay.finish()
        self.assertEqual(cold_result, result)

        tech_window_body = {
            'event_id': 1,
            'param_arg': next_window['pending']['payload']['candidates'][0],
        }
        completed, _, finish_frames = window_actions.apply(
            next_window, 'claim', tech_window_body, frozenset(), context,
            random_rules.Tape(rng=random.Random(1602)))
        self.assertIsNone(completed['pending'])
        self.assertEqual(len(_ack_frames(finish_frames, 88201)), 1)

        relic_window = _configured_reward(node_type=2, relic_ids=(1310017,))
        self.assertEqual(relic_window['pending']['queue'][0]['payload']['source'],
                         'relic_1310017')
        primary_id = relic_window['pending']['payload']['candidates'][0]
        relic_live_tape = random_rules.Tape(rng=random.Random(1603))
        promoted, _, promoted_frames = window_actions.apply(
            relic_window, 'claim', {'event_id': 1, 'param_arg': primary_id},
            frozenset((1310017,)), context, relic_live_tape)
        self.assertEqual(promoted['pending']['payload']['source'], 'relic_1310017')
        self.assertEqual(promoted['pending']['payload']['reward_type'], 'relic')
        self.assertEqual(len(promoted['pending']['payload']['candidates']), 3)
        self.assertEqual(len(_ack_frames(promoted_frames, 88201)), 1)

        picked_relic = promoted['pending']['payload']['candidates'][0]
        after_relic, relic_effect, relic_frames = window_actions.apply(
            promoted, 'claim', {'event_id': 2, 'param_arg': picked_relic},
            frozenset((1310017,)), context,
            random_rules.Tape(rng=random.Random(1604)))
        self.assertIsNone(after_relic['pending'])
        self.assertEqual(relic_effect['collection_add'], picked_relic)
        self.assertEqual(len(_ack_frames(relic_frames, 88201)), 1)

    def test_mechanism_windows_with_two_one_or_zero_unowned_and_claim_finish(self):
        all_mechanisms = sorted(engine._MECHANISM_IDS)
        for owned_count, expected_offers in ((2, 2), (3, 1)):
            owned = all_mechanisms[:owned_count]
            with self.subTest(owned_count=owned_count):
                active = _configured_reward(
                    attrs1=95, owned_mechanisms=owned)
                live_tape = random_rules.Tape(rng=random.Random(1700 + owned_count))
                before = deepcopy(active)
                claim = window_actions.apply(
                    active, 'claim', {
                        'event_id': 1,
                        'param_arg': active['pending']['payload']['candidates'][0],
                    }, frozenset(owned), _cross_context(), live_tape)
                mechanism_window, _, frames = claim
                self.assertEqual(mechanism_window['pending']['kind'], 'mechanism')
                candidates = mechanism_window['pending']['payload']['candidates']
                self.assertEqual(len(candidates), expected_offers)
                self.assertEqual(len(live_tape.tokens), expected_offers)
                self.assertEqual(len(_ack_frames(frames, 88201)), 1)
                self.assertEqual(active, before)

                selected = candidates[-1]
                finished, effect, finish_frames = window_actions.apply(
                    mechanism_window, 'claim', {'event_id': 11, 'param_arg': selected},
                    frozenset(owned), _cross_context(),
                    random_rules.Tape(rng=random.Random(1800 + owned_count)))
                self.assertIsNone(finished['pending'])
                self.assertEqual(effect['collection_add'], selected)
                self.assertEqual(len(_ack_frames(finish_frames, 88201)), 1)

        exhausted = _configured_reward(
            attrs1=95, owned_mechanisms=all_mechanisms)
        exhausted_before = deepcopy(exhausted)
        no_draw_tape = random_rules.Tape(rng=random.Random(1704))
        completed, _, frames = window_actions.apply(
            exhausted, 'claim', {
                'event_id': 1,
                'param_arg': exhausted['pending']['payload']['candidates'][0],
            }, frozenset(all_mechanisms), _cross_context(), no_draw_tape)
        self.assertIsNone(completed['pending'])
        self.assertEqual(completed['room_passed_count'], exhausted['room_passed_count'] + 1)
        self.assertEqual(no_draw_tape.tokens, [])
        self.assertEqual(len(_ack_frames(frames, 88201)), 1)
        self.assertEqual(exhausted, exhausted_before)

    def test_reroll_respects_elite_tier_keeps_count_and_charges_reset(self):
        active = _configured_reward(node_type=2, reset_points=2)
        before = deepcopy(active)
        body = {'event_id': 1}
        tape = random_rules.Tape(rng=random.Random(1901))
        result = window_actions.apply(
            active, 'reroll', body, frozenset(), _cross_context(), tape)
        rerolled, effect, frames = result
        current_count = len(before['pending']['payload']['candidates'])
        self.assertEqual(len(rerolled['pending']['payload']['candidates']), current_count)
        self.assertTrue(all(engine.ITEMS[str(item)]['sub_type'] >= 2
                            for item in rerolled['pending']['payload']['candidates']))
        self.assertEqual(rerolled['attrs'][7], before['attrs'][7] - 1)
        self.assertEqual(rerolled['pending']['revision'], before['next_pending_revision'])
        self.assertEqual(effect, {
            'reset_cost': 1, 'collection_adds': [], 'requires_outside_frame': False,
        })
        self.assertEqual([frame[0] for frame in frames[:3]], [88015, 88013, 88203])
        self.assertEqual(len(_ack_frames(frames, 88203)), 1)
        self.assertEqual(active, before)

        cold_tape = random_rules.Tape(tokens=tape.tokens)
        with patch.object(random_rules, 'SystemRandom', _forbid_external_random), \
                patch.object(random.Random, 'randrange', _forbid_external_random), \
                patch.object(random.Random, 'sample', _forbid_external_random), \
                patch.object(random.Random, 'randint', _forbid_external_random):
            cold = window_actions.apply(
                _cold_state(active), 'reroll', deepcopy(body), frozenset(),
                _cross_context(), cold_tape)
        cold_tape.finish()
        self.assertEqual(cold, result)

        no_points = deepcopy(active)
        no_points['attrs'][7] = 0
        no_points_before = deepcopy(no_points)
        invalid_tape = random_rules.Tape(rng=random.Random(1902))
        with self.assertRaises(ValueError):
            window_actions.apply(
                no_points, 'reroll', body, frozenset(), _cross_context(), invalid_tape)
        self.assertEqual(no_points, no_points_before)
        self.assertEqual(invalid_tape.tokens, [])

    def test_floor_advance_map_switch_and_ending_re_render(self):
        route = story_routes.RogueStoryRoutesTests()
        route.codec = natural._load_codec()
        story = route._driver_at_floor2_story()
        marker = story.resolve_story_event(
            403, [600202, 600221], cold_switch=False, switch_on_signal=False)
        marker_before = deepcopy(marker)
        switched, effect, switch_frames = window_actions.apply(
            marker, 'floor', {'sign': 2}, frozenset(), _cross_context(),
            random_rules.Tape(tokens=[]))
        self.assertTrue(switched['hidden'])
        self.assertEqual(effect['map_switch_sign'], 2)
        self.assertEqual(len(_ack_frames(switch_frames, 88009)), 1)
        self.assertEqual(marker, marker_before)

        advance_driver = route._driver_at_floor2_story()
        advance_driver.resolve_story_event(403, [600201, 600211])
        route._finish_floor2(advance_driver)
        self.assertEqual(advance_driver.state['floor_state'], 1)
        source = advance_driver.state
        live_tape = random_rules.Tape(rng=random.Random(2001))
        live = window_actions.apply(
            source, 'floor', {'sign': 1}, frozenset(), _cross_context(), live_tape)
        replay = random_rules.Tape(tokens=live_tape.tokens)
        with patch.object(random_rules, 'SystemRandom', _forbid_external_random), \
                patch.object(random.Random, 'randrange', _forbid_external_random), \
                patch.object(random.Random, 'sample', _forbid_external_random), \
                patch.object(random.Random, 'randint', _forbid_external_random):
            cold = window_actions.apply(
                _cold_state(source), 'floor', {'sign': 1}, frozenset(),
                _cross_context(), replay)
        replay.finish()
        self.assertEqual(cold, live)
        self.assertEqual(live[0]['floor'], 3)
        self.assertEqual(live[1], None)
        self.assertEqual(len(_ack_frames(live[2], 88009)), 1)

    def test_configured_plot_ack_and_duplicate_reject(self):
        route = story_routes.RogueStoryRoutesTests()
        route.codec = natural._load_codec()
        with patch.object(story_routes, 'StoryRunDriver', configured._ConfiguredStoryDriver):
            driver = route._driver_at_floor2_story()
            driver.resolve_story_event(403, [600201, 600211])
            route._finish_floor2(driver)
            route._advance_and_finish_floor3_before_ending(driver)
            driver.resolve_story_event(603, [600102])
            won, _identity = driver.enter_and_win_battle(703, step_gain=15)
            ending = engine.finish_configured_final_boss(
                won, 15, collection=driver.collection_set)

        before = deepcopy(ending)
        ready, effect, frames = window_actions.apply(
            ending, 'plot', {}, driver.collection_set, _cross_context(),
            random_rules.Tape(tokens=[]))
        self.assertEqual(ready['phase'], 'ready_settle')
        self.assertIsNone(effect)
        self.assertEqual(frames, [(88219, {'result': 0})])
        self.assertEqual(ending, before)
        self.assertEqual(len(_ack_frames(frames, 88219)), 1)

        with self.assertRaises(ValueError):
            window_actions.apply(
                ready, 'plot', {}, driver.collection_set, _cross_context(),
                random_rules.Tape(tokens=[]))
        repeated, repeat_effect, repeat_frames = window_actions.apply(
            ready, 'floor', {'sign': 1}, driver.collection_set, _cross_context(),
            random_rules.Tape(tokens=[]))
        self.assertEqual(repeated, ready)
        self.assertIsNone(repeat_effect)
        self.assertEqual(len(_ack_frames(repeat_frames, 88009)), 1)


if __name__ == '__main__':
    unittest.main()
