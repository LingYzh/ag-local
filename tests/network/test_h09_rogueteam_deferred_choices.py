"""Tests for lazy room-completion random preparation (`RunDecisions`) across real reducers."""
from copy import deepcopy
import json
import random
import unittest
from unittest.mock import patch

from v5_server.business import (
    h09_rogueteam as engine,
    h09_rogueteam_pool301 as relics,
    h09_rogueteam_preparation as preparation,
    h09_rogueteam_random as random_rules,
    h09_rogueteam_rules as rules,
)
from tests.network import (
    test_h09_rogueteam_configured_run as configured,
    test_h09_rogueteam_natural_run as nat_t,
    test_h09_rogueteam_story_routes as story_t,
)


_EXPECTED_PREP_SHA = 'bd25be892eb3c4fdf76297d09e3b79eceb8c186d126aad63ce38498669a6200c'
_EXPECTED_RULES_SHA = '726d3dc7ec183f710b477eb0d7ae5a9e17147f60d2363ecd19fd99d2d8743107'
_RELIC_1310006_INTENT = {'treasures': {'13100061': [1410101, 1410102]}}
_RARE2_PROGRAMS = tuple(
    pid for pid in sorted(engine.ALL_PROGRAM_ID_SET)
    if relics.treasure_default_rarity(pid) >= 2
)[:3]
_RARE1_PROGRAMS = tuple(
    pid for pid in sorted(engine.ALL_PROGRAM_ID_SET)
    if engine.ITEMS[str(pid)]['sub_type'] == 1
)[:4]


def _forbid_rng_cm():
    def _boom(*_args, **_kwargs):
        raise AssertionError('unexpected RNG access during cold replay or explicit call')

    return patch.multiple(random_rules, SystemRandom=_boom)


def _assert_no_decision_leak(testcase, *objects):
    stack = list(objects)
    while stack:
        current = stack.pop()
        testcase.assertNotIsInstance(current, preparation.RunDecisions)
        testcase.assertNotIsInstance(current, random_rules.Tape)
        if isinstance(current, dict):
            for key, value in current.items():
                stack.append(key)
                stack.append(value)
        elif isinstance(current, (list, tuple)):
            stack.extend(current)
        elif isinstance(current, (set, frozenset)):
            stack.extend(current)
    encoded = json.dumps(objects, ensure_ascii=True, allow_nan=False, default=str)
    testcase.assertNotIn('RunDecisions', encoded)


def _configure_active_floor1(
    *,
    unlocked_tech=(),
    open_node_id=302,
    node_type=7,
    node_param=10060,
    room_passed_count=4,
    attrs1=10,
    attrs20=100,
):
    unlocked = configured._tech_closure(unlocked_tech) if unlocked_tech else frozenset()
    _before, started = configured._start_configured(
        unlocked=unlocked, difficulty=2, maximum=2)
    state = started['active']
    cleared_ids = {102} if open_node_id == 201 else ({102, 201} if open_node_id == 302 else set())
    for node in state['nodes']:
        nid = node['node_id']
        if nid in cleared_ids:
            node['state'] = 3
        elif node['col'] == 1 and 102 in cleared_ids:
            node['state'] = 2
        elif node['col'] == 2 and 201 in cleared_ids:
            node['state'] = 2
        elif nid == open_node_id:
            node['state'] = 0
            node['node_type'] = node_type
            node['param'] = node_param
    state['room_passed_count'] = room_passed_count
    state['attrs'][1] = attrs1
    state['attrs'][20] = attrs20
    return state


def _install_gift_and_upgrade_relics(state, *, treasures=(), gift=True, upgrade=True):
    state['treasures'] = [{'id': pid, 'rare': 1} for pid in treasures]
    ids = ([1310016] if gift else []) + ([1310022] if upgrade else [])
    for item_id in ids:
        relics.apply_relic_acquisition(state, item_id, frozenset())
    runtime = relics.ensure_runtime(state)
    if gift:
        runtime['counters']['13100161']['moment_time'] = 2
    if upgrade:
        runtime['counters']['13100222']['moment_time'] = 2


def _grant_mechanisms(state, item_ids):
    contributions = {
        1200001: {'25': 1},
        1200002: {'27': 1},
        1200003: {'15': 20, '16': 20, '17': 20},
        1200004: {},
    }
    for item_id in item_ids:
        if item_id in state['other_items']:
            continue
        state['other_items'].append(item_id)
        acquisition = state['next_mechanism']
        state['next_mechanism'] = acquisition + 1
        contribution = contributions[item_id]
        missing = [key for key in contribution if int(key) not in state['attrs']]
        state['mechanisms'][str(item_id)] = {
            'acquisition': acquisition,
            'remaining': 2 if item_id == 1200003 else 1,
            'contribution': dict(contribution),
            'missing': missing,
        }
        for key, amount in contribution.items():
            attr = int(key)
            state['attrs'][attr] = state['attrs'].get(attr, 0) + amount


def _legacy_state_at_rest():
    driver = nat_t.NaturalRunDriver(nat_t._load_codec())
    driver.start({502: {'node_type': 6, 'param': 50010}})
    state = driver.state
    for nid in (102, 201, 302, 401):
        node = next(n for n in state['nodes'] if n['node_id'] == nid)
        node['state'] = 3
        col = node['col']
        for peer in state['nodes']:
            if peer['col'] == col and peer['node_id'] != nid:
                peer['state'] = 2
    next(n for n in state['nodes'] if n['node_id'] == 502)['state'] = 0
    for n in state['nodes']:
        if n['col'] == 5 and n['node_id'] != 502:
            n['state'] = 2
    state['room_passed_count'] = 4
    return state


class RogueDeferredChoicesTests(unittest.TestCase):
    def cold_replay(self, fn, tape):
        with _forbid_rng_cm(), \
             patch('random.Random.randint', nat_t._forbid_rng), \
             patch('random.Random.choice', nat_t._forbid_rng), \
             patch('random.Random.sample', nat_t._forbid_rng), \
             patch('random.Random.random', nat_t._forbid_rng):
            replay = random_rules.Tape(tokens=tape.tokens)
            result = fn(replay)
            replay.finish()
        return result

    def test_contract_pins_and_run_decisions_strict_adapter(self):
        self.assertEqual(preparation.RULES_SHA256, _EXPECTED_PREP_SHA)
        self.assertEqual(rules.RULES_SHA256, _EXPECTED_RULES_SHA)

        class SubTape(random_rules.Tape):
            pass

        for bad_tape in (None, {}, random.Random(1), SubTape()):
            with self.assertRaises(ValueError):
                preparation.RunDecisions(bad_tape)

        tape = random_rules.Tape(rng=random.Random(11))
        decisions = preparation.RunDecisions(tape)
        first_gain = decisions.step_gain()
        self.assertIs(type(first_gain), int)
        self.assertIn(first_gain, range(10, 16))
        self.assertEqual(len(tape.tokens), 1)
        # Reuses single action gain on repeated calls without drawing another token.
        self.assertEqual(decisions.step_gain(), first_gain)
        self.assertEqual(decisions.step_gain(), first_gain)
        self.assertEqual(len(tape.tokens), 1)

        state = _configure_active_floor1()
        mech_tape = random_rules.Tape(rng=random.Random(22))
        picked = preparation.RunDecisions(mech_tape).mechanism_choices(state)
        self.assertEqual(len(picked), 3)
        self.assertTrue(set(picked).issubset(engine._MECHANISM_IDS))
        self.assertEqual(len(mech_tape.tokens), 3)

        _grant_mechanisms(state, (1200001, 1200003))
        rem_tape = random_rules.Tape(rng=random.Random(23))
        rem_picked = preparation.RunDecisions(rem_tape).mechanism_choices(state)
        self.assertEqual(set(rem_picked), {1200002, 1200004})
        self.assertEqual(len(rem_tape.tokens), 2)

        _grant_mechanisms(state, (1200002, 1200004))
        exhausted_tape = random_rules.Tape(rng=random.Random(24))
        self.assertEqual(preparation.RunDecisions(exhausted_tape).mechanism_choices(state), [])
        self.assertEqual(exhausted_tape.tokens, [])

        # finish_intent rejects non-completed state without drawing.
        not_finishing = _configure_active_floor1(room_passed_count=4)
        not_finishing['node_id'] = 302
        next(n for n in not_finishing['nodes'] if n['node_id'] == 302)['state'] = 1
        bad_finish_tape = random_rules.Tape()
        with self.assertRaises(ValueError):
            preparation.RunDecisions(bad_finish_tape).finish_intent(
                not_finishing, 302, 7, frozenset(), frozenset())
        self.assertEqual(bad_finish_tape.tokens, [])

        # Subclass, Tape, arbitrary callable, and duck-typed objects must not satisfy _is_run_decisions.
        class SubDecisions(preparation.RunDecisions):
            pass

        class DuckDecisions:
            def step_gain(self):
                return 12

            def mechanism_choices(self, _state):
                return [1200001, 1200002, 1200003]

            def finish_intent(self, *_args):
                return {}

        opened, _, _ = engine.open_choice_event(
            _configure_active_floor1(node_param=10020), 302,
            cross_run_context=nat_t._zero_cross_run_context())
        for fake in (SubDecisions(random_rules.Tape()), random_rules.Tape(), lambda: 12, DuckDecisions()):
            self.assertFalse(engine._is_run_decisions(fake))
            self.assertTrue(engine._is_explicit_arg(fake))
            snap = deepcopy(opened)
            with self.assertRaises(ValueError):
                engine.choose_choice_event(
                    opened, opened['pending']['revision'], 100201,
                    event_intent={'treasures': {'1002012': [1410101]}},
                    cross_run_context=nat_t._zero_cross_run_context(),
                    finish_gain=fake)
            self.assertEqual(opened, snap)

    def test_event_acquiring_domain_items_updates_pool_and_treasures_before_finish_intent(self):
        # Part A: Single-action event 10020 -> 100201 acquires program 1410101 into empty treasures
        # and immediately resolves RunDecisions.finish_intent for 1310022 upgrade in that same action.
        s_one = _configure_active_floor1(
            unlocked_tech=(), node_param=10020, room_passed_count=4, attrs1=10, attrs20=100)
        _install_gift_and_upgrade_relics(s_one, treasures=(), gift=False, upgrade=True)
        op_one, _, _ = engine.open_choice_event(
            s_one, 302, cross_run_context=nat_t._zero_cross_run_context())
        op_one_before = deepcopy(op_one)

        def single_action_fn(tape_obj):
            source = preparation.RunDecisions(tape_obj)
            return engine.choose_choice_event(
                op_one, op_one['pending']['revision'], 100201,
                event_intent={'treasures': {'1002012': [1410101]}},
                cross_run_context=nat_t._zero_cross_run_context(),
                finish_gain=source, mechanism_choices=source, finish_intent=source)

        t_one = random_rules.Tape(rng=random.Random(300))
        c1, e1, f1 = single_action_fn(t_one)
        self.assertEqual(op_one, op_one_before)
        _assert_no_decision_leak(self, c1, e1, f1)
        self.assertEqual(self.cold_replay(single_action_fn, t_one), (c1, e1, f1))
        self.assertIsNone(c1['pending'])
        self.assertEqual(c1['treasures'], [{'id': 1410101, 'rare': 2}])
        self.assertEqual(len(t_one.tokens), 2)
        explicit_one = engine.choose_choice_event(
            op_one, op_one['pending']['revision'], 100201,
            event_intent={'treasures': {'1002012': [1410101]}},
            cross_run_context=nat_t._zero_cross_run_context(),
            finish_gain=c1['attrs'][1] - op_one['attrs'][1] - 10,
            finish_intent={'upgrade_target': 1410101})
        self.assertEqual(explicit_one, (c1, e1, f1))

        # Part B: 10060 -> 100602 acquires 1310006 + [1410101, 1410102] and jumps to 10062 (0 draws);
        # closing opt_id=0 resolves 11103 + 1310016 (excludes 1310006) + 1310022 (upgrades [1410101/2]).
        base = _configure_active_floor1(
            unlocked_tech=(11103,), node_param=10060,
            room_passed_count=4, attrs1=10, attrs20=100)
        _install_gift_and_upgrade_relics(base, treasures=())
        opened, _, _ = engine.open_choice_event(
            base, 302, cross_run_context=nat_t._zero_cross_run_context())
        event_intent = {'relics': {'1006021': [1310006]}, 'relic_intent': _RELIC_1310006_INTENT}
        jump_tape = random_rules.Tape()
        jump_src = preparation.RunDecisions(jump_tape)
        step1, _, _ = engine.choose_choice_event(
            opened, opened['pending']['revision'], 100602,
            event_intent=event_intent, cross_run_context=nat_t._zero_cross_run_context(),
            finish_gain=jump_src, mechanism_choices=jump_src, finish_intent=jump_src)
        self.assertEqual(step1['pending']['payload'], {'event_id': 10062, 'options': []})
        self.assertEqual(jump_tape.tokens, [])

        step1_before = deepcopy(step1)

        def finish_10062_fn(tape_obj):
            source = preparation.RunDecisions(tape_obj)
            return engine.choose_choice_event(
                step1, step1['pending']['revision'], 0,
                cross_run_context=nat_t._zero_cross_run_context(),
                finish_gain=source, mechanism_choices=source, finish_intent=source)

        tape = random_rules.Tape(rng=random.Random(301))
        cand, eff, frames = finish_10062_fn(tape)
        self.assertEqual(step1, step1_before)
        _assert_no_decision_leak(self, cand, eff, frames)
        self.assertEqual(self.cold_replay(finish_10062_fn, tape), (cand, eff, frames))

        self.assertIsNone(cand['pending'])
        self.assertEqual(cand['room_passed_count'], 5)
        # step_gain + 1310016 gift + 1310022 upgrade_target = 3 tokens (0 mechanism tokens).
        self.assertEqual(len(tape.tokens), 3)
        self.assertEqual(cand['effect_runtime']['counters']['13100161']['moment_time'], 3)
        self.assertEqual(cand['effect_runtime']['counters']['13100222']['moment_time'], 3)
        rare_by_id = {row['id']: row['rare'] for row in cand['treasures']}
        self.assertEqual(set(rare_by_id), {1410101, 1410102})
        self.assertEqual(sorted(rare_by_id.values()), [2, 2])
        added_relics = set(cand['other_items']) - set(step1['other_items'])
        self.assertEqual(len(added_relics), 1)
        gift = next(iter(added_relics))
        self.assertNotIn(gift, {1310006, 1310016, 1310022})

    def test_configured_reward_acquiring_1310006_updates_finish_intent_domain(self):
        # Single claim_configured_reward acquires 1310006 + [1410101, 1410102] into empty treasures
        # and resolves RunDecisions.finish_intent for 1310022 upgrade on the same room finish.
        base = _configure_active_floor1(
            unlocked_tech=(), open_node_id=302, node_type=2, node_param=4101201,
            room_passed_count=4, attrs1=10, attrs20=100)
        _install_gift_and_upgrade_relics(base, treasures=(), gift=False, upgrade=True)
        selected = engine.select_battle_node(base, 302)
        fighting, identity = engine.prepare_battle(
            selected, battle_type=78, destination=302, battle_times=1, bid=100011, attempt=1)
        won, _, _ = engine.apply_battle_result(fighting, identity, 1, None)
        avail = [i for i in relics.POOL301_IDS if i not in set(won['other_items']) | {1310006}]
        won_reward = engine.prepare_configured_battle_reward(
            won, {'branch': 'relic'}, [1310006, avail[0], avail[1]], 10)
        before = deepcopy(won_reward)

        def claim_fn(tape_obj):
            source = preparation.RunDecisions(tape_obj)
            return engine.claim_configured_reward(
                won_reward, won_reward['pending']['revision'], 1310006, frozenset(),
                relic_intent=_RELIC_1310006_INTENT,
                mechanism_choices=source,
                finish_intent=source,
                cross_run_context=nat_t._zero_cross_run_context())

        tape = random_rules.Tape(rng=random.Random(302))
        cand, eff, frames = claim_fn(tape)
        self.assertEqual(won_reward, before)
        _assert_no_decision_leak(self, cand, eff, frames)
        self.assertEqual(self.cold_replay(claim_fn, tape), (cand, eff, frames))
        self.assertIsNone(cand['pending'])
        self.assertEqual(len(tape.tokens), 1)
        self.assertIn(1310006, cand['other_items'])
        upgraded = next(row['id'] for row in cand['treasures'] if row['rare'] == 2)
        self.assertIn(upgraded, (1410101, 1410102))
        exp = engine.claim_configured_reward(
            won_reward, won_reward['pending']['revision'], 1310006, frozenset(),
            relic_intent=_RELIC_1310006_INTENT,
            finish_intent={'upgrade_target': upgraded},
            cross_run_context=nat_t._zero_cross_run_context())
        self.assertEqual(exp, (cand, eff, frames))

    def test_story_403_map_switch_completion_allows_finishing_node_in_run_decisions(self):
        driver = story_t.StoryRunDriver(nat_t._load_codec())
        driver.start({})
        driver.enter_and_win_battle(102, step_gain=15)
        driver.enter_and_win_battle(203, step_gain=15)
        driver.resolve_choice_event(302, [100101], finish_gain=15)
        driver.resolve_choice_event(401, [100101], finish_gain=15)
        driver.resolve_choice_event(502, [100101], finish_gain=15)
        driver.visit_shop(603, step_gain=15, buy_indices=())
        driver.enter_and_win_battle(703, step_gain=15)
        driver.advance_to_next_floor(2, {
            302: {'node_type': 7, 'param': 10080},
            502: {'node_type': 7, 'param': 10080},
        })
        driver.enter_and_win_battle(102, step_gain=15, mechanism_choices=driver.available_mechanism_choices())
        driver.enter_and_win_battle(203, step_gain=15, mechanism_choices=driver.available_mechanism_choices())
        driver.resolve_choice_room(302, 100802, finish_gain=15, claim_mechanism_id=1200001)
        # Arm 1310022 (fires on all node types including story node_type=8) + rare-1 program.
        driver.state['treasures'] = [{'id': _RARE1_PROGRAMS[0], 'rare': 1}]
        relics.apply_relic_acquisition(driver.state, 1310022, frozenset())
        relics.ensure_runtime(driver.state)['counters']['13100222']['moment_time'] = 2
        opened, _, _ = engine.open_story_event(
            driver.state, 403, cross_run_context=nat_t._zero_cross_run_context())

        # Step 1: 600202 jumps to 60022 (zero draws).
        jump_tape = random_rules.Tape()
        jump_src = preparation.RunDecisions(jump_tape)
        step1, _, _ = engine.choose_story_event(
            opened, opened['pending']['revision'], 600202,
            cross_run_context=nat_t._zero_cross_run_context(),
            finish_gain=jump_src, mechanism_choices=jump_src, finish_intent=jump_src)
        self.assertEqual(jump_tape.tokens, [])
        self.assertEqual(step1['pending']['payload']['event_id'], 60022)

        # Step 2: 600221 sets map_switch AND marks room 403 state=3 before RunDecisions.finish_intent.
        step1_before = deepcopy(step1)

        def finish_story_fn(tape_obj):
            source = preparation.RunDecisions(tape_obj)
            return engine.choose_story_event(
                step1, step1['pending']['revision'], 600221,
                cross_run_context=nat_t._zero_cross_run_context(),
                finish_gain=source, mechanism_choices=source, finish_intent=source)

        tape = random_rules.Tape(rng=random.Random(403))
        cand, eff, frames = finish_story_fn(tape)
        self.assertEqual(step1, step1_before)
        _assert_no_decision_leak(self, cand, eff, frames)
        self.assertEqual(self.cold_replay(finish_story_fn, tape), (cand, eff, frames))
        self.assertIsNotNone(cand['map_switch'])
        self.assertEqual(cand['map_switch']['source_node_id'], 403)
        self.assertEqual(cand['effect_runtime']['counters']['13100222']['moment_time'], 3)
        self.assertEqual(cand['treasures'][0]['rare'], 2)
        # 1 step_gain + 1 upgrade_target (0 mechanism tokens, since threshold wasn't crossed here).
        self.assertEqual(len(tape.tokens), 2)

    def test_threshold_popup_claim_mechanism_exhaustion_and_nonthreshold_boundary(self):
        # 1) Crossing threshold opens mechanism popup: draws step_gain (1) + mechanism_choices (3) ONLY (0 finish draws).
        base = _configure_active_floor1(
            unlocked_tech=(11103,), node_param=10020,
            room_passed_count=4, attrs1=95, attrs20=100)
        _install_gift_and_upgrade_relics(base, treasures=_RARE1_PROGRAMS[2:4])
        opened, _, _ = engine.open_choice_event(
            base, 302, cross_run_context=nat_t._zero_cross_run_context())
        event_intent = {'treasures': {'1002012': [_RARE1_PROGRAMS[0]]}}

        def cross_fn(tape_obj):
            source = preparation.RunDecisions(tape_obj)
            return engine.choose_choice_event(
                opened, opened['pending']['revision'], 100201,
                event_intent=event_intent,
                cross_run_context=nat_t._zero_cross_run_context(),
                finish_gain=source, mechanism_choices=source, finish_intent=source)

        cross_tape = random_rules.Tape(rng=random.Random(410))
        popup_state, popup_eff, popup_frames = cross_fn(cross_tape)
        self.assertEqual(self.cold_replay(cross_fn, cross_tape), (popup_state, popup_eff, popup_frames))
        _assert_no_decision_leak(self, popup_state, popup_eff, popup_frames)
        self.assertEqual(popup_state['pending']['kind'], 'mechanism')
        # 1 step_gain + 3 sample tokens for mechanism_choices = 4 tokens; 0 finish_intent draws!
        self.assertEqual(len(cross_tape.tokens), 4)
        self.assertEqual(popup_state['effect_runtime']['counters']['13100161']['moment_time'], 2)
        self.assertEqual(popup_state['effect_runtime']['counters']['13100222']['moment_time'], 2)

        chosen_mech = popup_state['pending']['payload']['candidates'][0]

        def claim_fn(tape_obj):
            source = preparation.RunDecisions(tape_obj)
            return engine.claim_threshold_mechanism(
                popup_state, popup_state['pending']['revision'], chosen_mech, frozenset(),
                finish_intent=source)

        claim_tape = random_rules.Tape(rng=random.Random(411))
        done_state, done_eff, done_frames = claim_fn(claim_tape)
        self.assertEqual(self.cold_replay(claim_fn, claim_tape), (done_state, done_eff, done_frames))
        self.assertIsNone(done_state['pending'])
        self.assertEqual(done_state['effect_runtime']['counters']['13100161']['moment_time'], 3)
        self.assertEqual(done_state['effect_runtime']['counters']['13100222']['moment_time'], 3)
        self.assertEqual(len(claim_tape.tokens), 2)

        # 2) All 4 mechanisms exhausted: crossing threshold draws 0 mechanism tokens and resolves finish_intent inline.
        exhausted_open = deepcopy(opened)
        _grant_mechanisms(exhausted_open, sorted(engine._MECHANISM_IDS))

        def exhausted_fn(tape_obj):
            source = preparation.RunDecisions(tape_obj)
            return engine.choose_choice_event(
                exhausted_open, exhausted_open['pending']['revision'], 100201,
                event_intent=event_intent,
                cross_run_context=nat_t._zero_cross_run_context(),
                finish_gain=source, mechanism_choices=source, finish_intent=source)

        ex_tape = random_rules.Tape(rng=random.Random(412))
        ex_cand, ex_eff, ex_frames = exhausted_fn(ex_tape)
        self.assertEqual(self.cold_replay(exhausted_fn, ex_tape), (ex_cand, ex_eff, ex_frames))
        self.assertIsNone(ex_cand['pending'])
        self.assertEqual(ex_cand['effect_runtime']['counters']['13100161']['moment_time'], 3)
        self.assertEqual(ex_cand['effect_runtime']['counters']['13100222']['moment_time'], 3)
        # 1 step_gain + 1 gift + 1 upgrade = 3 tokens (0 mechanism tokens).
        self.assertEqual(len(ex_tape.tokens), 3)

        # 3) Non-threshold boundary: RunDecisions mechanism_choices is ignored (0 draws), explicit list still rejected.
        below = deepcopy(opened)
        below['attrs'][1] = 10
        below_snap = deepcopy(below)
        for bad_explicit in ([], [1200001, 1200002, 1200003]):
            with self.assertRaises(ValueError):
                engine.choose_choice_event(
                    below, below['pending']['revision'], 100201,
                    event_intent=event_intent,
                    cross_run_context=nat_t._zero_cross_run_context(),
                    finish_gain=12, mechanism_choices=bad_explicit)
            self.assertEqual(below, below_snap)

    def test_zero_draw_nonfinishing_jump_queue_rest_and_reward_branches(self):
        # 1) Choice event jump (10040 -> 100401 -> 10041) draws ZERO tokens from RunDecisions.
        s_jump = _configure_active_floor1(node_param=10040)
        opened_jump, _, _ = engine.open_choice_event(
            s_jump, 302, cross_run_context=nat_t._zero_cross_run_context())
        jump_tape = random_rules.Tape()
        jump_src = preparation.RunDecisions(jump_tape)
        jumped, _, _ = engine.choose_choice_event(
            opened_jump, opened_jump['pending']['revision'], 100401,
            cross_run_context=nat_t._zero_cross_run_context(),
            finish_gain=jump_src, mechanism_choices=jump_src, finish_intent=jump_src)
        self.assertEqual(jumped['pending']['payload']['event_id'], 10041)
        self.assertEqual(jump_tape.tokens, [])

        # 2) 1200002 extra event queued keeps RunDecisions at zero draws; explicit still raises.
        s_q = _configure_active_floor1(node_param=10020)
        _grant_mechanisms(s_q, (1200002,))
        opened_q, _, _ = engine.open_choice_event(
            s_q, 302, extra_event=20070, cross_run_context=nat_t._zero_cross_run_context())
        self.assertEqual(len(opened_q['pending']['queue']), 1)
        q_tape = random_rules.Tape()
        q_src = preparation.RunDecisions(q_tape)
        promoted_q, _, _ = engine.choose_choice_event(
            opened_q, opened_q['pending']['revision'], 100201,
            event_intent={'treasures': {'1002012': [_RARE1_PROGRAMS[0]]}},
            cross_run_context=nat_t._zero_cross_run_context(),
            finish_gain=q_src, mechanism_choices=q_src, finish_intent=q_src)
        self.assertEqual(promoted_q['pending']['payload']['event_id'], 20070)
        self.assertEqual(q_tape.tokens, [])
        with self.assertRaises(ValueError):
            engine.choose_choice_event(
                opened_q, opened_q['pending']['revision'], 100201,
                event_intent={'treasures': {'1002012': [_RARE1_PROGRAMS[0]]}},
                cross_run_context=nat_t._zero_cross_run_context(),
                finish_gain=12)

        # 3) Legacy 10010 with non-empty queue ignores RunDecisions with zero draws.
        s_10010 = nat_t.NaturalRunDriver(nat_t._load_codec()).start({302: {'node_type': 7, 'param': 10010}})
        for nid in (102, 201):
            node = next(n for n in s_10010['nodes'] if n['node_id'] == nid)
            node['state'] = 3
            for peer in s_10010['nodes']:
                if peer['col'] == node['col'] and peer['node_id'] != nid:
                    peer['state'] = 2
        next(n for n in s_10010['nodes'] if n['node_id'] == 302)['state'] = 0
        _grant_mechanisms(s_10010, (1200002,))
        open_10010 = engine.open_event_10010(s_10010, 302, extra_event=10010)
        t_10010 = random_rules.Tape()
        d_10010 = preparation.RunDecisions(t_10010)
        adv_10010 = engine.choose_event_10010(
            open_10010, open_10010['pending']['revision'], 100101,
            finish_gain=d_10010, mechanism_choices=d_10010, finish_intent=d_10010)
        self.assertEqual(adv_10010['pending']['payload']['event_id'], 10011)
        self.assertEqual(t_10010.tokens, [])
        promoted_10010 = engine.choose_event_10010(
            adv_10010, adv_10010['pending']['revision'], 0,
            finish_gain=d_10010, mechanism_choices=d_10010, finish_intent=d_10010)
        self.assertEqual(promoted_10010['pending']['payload']['event_id'], 10010)
        self.assertEqual(t_10010.tokens, [])
        with self.assertRaises(ValueError):
            engine.choose_event_10010(adv_10010, adv_10010['pending']['revision'], 0, finish_gain=12)

        # 4) Rest 500101 recruit window & recruit_rest_heroes with queued 50011 draw ZERO tokens; empty queue draws.
        rest_base = _legacy_state_at_rest()
        rest_open, _, _ = engine.open_rest_event(rest_base, 502)
        squad_ids = {h['hero_id'] for h in rest_open['heroes']}
        cand_heroes = [h for h in sorted(nat_t._OWNED_HEROES) if h not in squad_ids][:3]
        rest_tape = random_rules.Tape()
        rest_src = preparation.RunDecisions(rest_tape)
        rec_win, _, _ = engine.choose_rest_event(
            rest_open, rest_open['pending']['revision'], 500101,
            recruit_candidates=cand_heroes, recruit_step_gain=11,
            follow_event_id=50011, cross_run_context=nat_t._zero_cross_run_context(),
            finish_gain=rest_src, mechanism_choices=rest_src, finish_intent=rest_src)
        self.assertEqual(rec_win['pending']['kind'], 'recruit')
        self.assertEqual(rest_tape.tokens, [])
        after_rec_q, _, _ = engine.recruit_rest_heroes(
            rec_win, rec_win['pending']['revision'], [cand_heroes[0]],
            mechanism_choices=rest_src, finish_intent=rest_src,
            cross_run_context=nat_t._zero_cross_run_context())
        self.assertEqual(after_rec_q['pending']['kind'], 'event')
        self.assertEqual(after_rec_q['pending']['payload']['event_id'], 50011)
        self.assertEqual(rest_tape.tokens, [])
        with self.assertRaises(ValueError):
            engine.recruit_rest_heroes(
                rec_win, rec_win['pending']['revision'], [cand_heroes[0]],
                mechanism_choices=[1200001, 1200002, 1200003],
                cross_run_context=nat_t._zero_cross_run_context())

        # Empty-queue recruit completion finishes room and draws mechanism_choices (3 tokens).
        rec_no_q = deepcopy(rec_win)
        rec_no_q['pending']['queue'] = []
        rec_no_q['attrs'][1] = 95
        rec_no_q['attrs'][20] = 100
        rec_done_tape = random_rules.Tape(rng=random.Random(510))
        rec_done_src = preparation.RunDecisions(rec_done_tape)
        rec_done, _, _ = engine.recruit_rest_heroes(
            rec_no_q, rec_no_q['pending']['revision'], [cand_heroes[0]],
            mechanism_choices=rec_done_src, finish_intent=rec_done_src,
            cross_run_context=nat_t._zero_cross_run_context())
        self.assertEqual(rec_done['pending']['kind'], 'mechanism')
        self.assertEqual(len(rec_done_tape.tokens), 3)

        # 5) prepare_configured_battle_reward / enter_configured_exempt_room / claim_configured_reward(followup) / claim_battle_treasure.
        s_reward = _configure_active_floor1(
            unlocked_tech=(), open_node_id=302, node_type=2, node_param=4101201, room_passed_count=4)
        sel = engine.select_battle_node(s_reward, 302)
        fg, ident = engine.prepare_battle(
            sel, battle_type=78, destination=302, battle_times=1, bid=100021, attempt=1)
        won, _, _ = engine.apply_battle_result(fg, ident, 1, None)
        t_zero = random_rules.Tape()
        d_zero = preparation.RunDecisions(t_zero)
        drop_p = preparation.prepare_configured_drop(won, random_rules.Tape(rng=random.Random(61)))
        prep_rew = engine.prepare_configured_battle_reward(
            won, drop_p['drop_intent'], drop_p['choices'], 10,
            mechanism_choices=d_zero, finish_intent=d_zero)
        self.assertIsNotNone(prep_rew['pending'])
        self.assertEqual(t_zero.tokens, [])

        s_ex = _configure_active_floor1(unlocked_tech=(10699,), open_node_id=102, node_type=1, node_param=4101101)
        drop_ex = preparation.prepare_configured_drop(s_ex, random_rules.Tape(rng=random.Random(62)), exempt_node=102)
        prep_ex, _, _ = engine.enter_configured_exempt_room(
            s_ex, 102, drop_ex['drop_intent'], drop_ex['choices'], 10,
            mechanism_choices=d_zero, finish_intent=d_zero)
        self.assertIsNotNone(prep_ex['pending'])
        self.assertEqual(t_zero.tokens, [])

        s_rew_odd = _configure_active_floor1(
            unlocked_tech=(10399,), open_node_id=302, node_type=2, node_param=4101201, room_passed_count=0)
        sel2 = engine.select_battle_node(s_rew_odd, 302)
        fg2, ident2 = engine.prepare_battle(
            sel2, battle_type=78, destination=302, battle_times=1, bid=100022, attempt=1)
        won2, _, _ = engine.apply_battle_result(fg2, ident2, 1, None)
        drop_odd = preparation.prepare_configured_drop(won2, random_rules.Tape(rng=random.Random(63)))
        prep_trailing = engine.prepare_configured_battle_reward(
            won2, drop_odd['drop_intent'], drop_odd['choices'], 10)
        pick_odd = drop_odd['choices'][0]
        odd_relic_intent = (
            preparation.prepare_relic_intent(prep_trailing, pick_odd, random_rules.Tape(rng=random.Random(64)))
            if prep_trailing['pending']['payload']['reward_type'] == 'relic' else None
        )
        claimed_trailing, _, _ = engine.claim_configured_reward(
            prep_trailing, prep_trailing['pending']['revision'], pick_odd, frozenset(),
            relic_intent=odd_relic_intent,
            followup_choices=list(_RARE2_PROGRAMS[:3]),
            mechanism_choices=d_zero, finish_intent=d_zero,
            cross_run_context=nat_t._zero_cross_run_context())
        self.assertEqual(claimed_trailing['pending']['kind'], 'reward')
        self.assertEqual(t_zero.tokens, [])

        leg_b = nat_t.NaturalRunDriver(nat_t._load_codec()).start({})
        leg_b['pending'] = dict(
            run_id=leg_b['run_id'], floor=leg_b['floor'], hidden=leg_b['hidden'],
            map_id=leg_b['map_id'], node_id=102, kind='reward', revision=leg_b['next_pending_revision'],
            payload={'candidates': list(_RARE1_PROGRAMS[:3]), 'new_flags': [1, 1, 1],
                     'reward_type': 'treasure', 'step_gain': 10, 'drop_type': 1},
            queue=[{'kind': 'reward', 'payload': {'candidates': list(relics.POOL301_IDS[:3]),
                    'new_flags': [1, 1, 1], 'reward_type': 'relic', 'step_gain': 10, 'drop_type': 1}}])
        leg_b['next_pending_revision'] += 1
        leg_b['node_id'] = 102
        next(n for n in leg_b['nodes'] if n['node_id'] == 102)['state'] = 1
        adv_b, _, _ = engine.claim_battle_treasure(
            leg_b, leg_b['pending']['revision'], _RARE1_PROGRAMS[0], frozenset(),
            mechanism_choices=d_zero, finish_intent=d_zero)
        self.assertEqual(adv_b['pending']['kind'], 'reward')
        self.assertEqual(t_zero.tokens, [])

    def test_event_battle_opening_trailing_resume_and_direct_program_reward_finish_gain(self):
        # 1) Opening EVENT_BATTLE_OPTIONS (30070 -> 300701) draws 0 tokens from RunDecisions.
        s_open_eb = _configure_active_floor1(node_param=30070)
        opened_eb, _, _ = engine.open_choice_event(
            s_open_eb, 302, cross_run_context=nat_t._zero_cross_run_context())
        t0 = random_rules.Tape()
        d0 = preparation.RunDecisions(t0)
        battle_win_pending, _, _ = engine.choose_choice_event(
            opened_eb, opened_eb['pending']['revision'], 300701,
            cross_run_context=nat_t._zero_cross_run_context(),
            finish_gain=d0, mechanism_choices=d0, finish_intent=d0)
        self.assertEqual(battle_win_pending['pending']['kind'], 'battle')
        self.assertEqual(t0.tokens, [])

        # 2) resolve_configured_event_battle with outer_queue non-empty (1200002 extra event -> has_trailing_event=True)
        # ignores RunDecisions finish_gain with 0 draws (pending['payload']['step_gain'] is None).
        s_trail = _configure_active_floor1(node_param=30070, room_passed_count=4)
        _grant_mechanisms(s_trail, (1200002,))
        op_t, _, _ = engine.open_choice_event(
            s_trail, 302, extra_event=20070, cross_run_context=nat_t._zero_cross_run_context())
        bt_t, _, _ = engine.choose_choice_event(
            op_t, op_t['pending']['revision'], 300701,
            cross_run_context=nat_t._zero_cross_run_context())
        fg_t, id_t = engine.prepare_battle(
            bt_t, battle_type=78, destination=302, battle_times=1, bid=100031, attempt=1)
        won_t, _, _ = engine.apply_battle_result(fg_t, id_t, 1, None)
        t_trail = random_rules.Tape()
        d_trail = preparation.RunDecisions(t_trail)
        res_trail, _, _ = engine.resolve_configured_event_battle(
            won_t, choices=list(_RARE1_PROGRAMS[:3]),
            finish_gain=d_trail, mechanism_choices=d_trail, finish_intent=d_trail,
            cross_run_context=nat_t._zero_cross_run_context())
        self.assertEqual(res_trail['pending']['kind'], 'reward')
        self.assertIsNone(res_trail['pending']['payload']['step_gain'])
        self.assertEqual(t_trail.tokens, [])

        # 3) resolve_configured_event_battle with resume_event_id > 0 (30050 -> 300501 -> 30051) draws 0 tokens.
        s_res = _configure_active_floor1(node_param=30050)
        op_r, _, _ = engine.open_choice_event(
            s_res, 302, cross_run_context=nat_t._zero_cross_run_context())
        bt_r, _, _ = engine.choose_choice_event(
            op_r, op_r['pending']['revision'], 300501,
            cross_run_context=nat_t._zero_cross_run_context())
        fg_r, id_r = engine.prepare_battle(
            bt_r, battle_type=78, destination=302, battle_times=1, bid=100032, attempt=1)
        won_r, _, _ = engine.apply_battle_result(fg_r, id_r, 1, None)
        t_res = random_rules.Tape()
        d_res = preparation.RunDecisions(t_res)
        res_res, _, _ = engine.resolve_configured_event_battle(
            won_r, finish_gain=d_res, mechanism_choices=d_res, finish_intent=d_res,
            cross_run_context=nat_t._zero_cross_run_context())
        self.assertEqual(res_res['pending']['kind'], 'event')
        self.assertEqual(res_res['pending']['payload']['event_id'], 30051)
        self.assertEqual(t_res.tokens, [])
        with self.assertRaises(ValueError):
            engine.resolve_configured_event_battle(
                won_r, finish_gain=12, cross_run_context=nat_t._zero_cross_run_context())

        # 4) resolve_configured_event_battle with has_trailing_event=False draws ONLY step_gain (1 token).
        s_dir = _configure_active_floor1(unlocked_tech=(), node_param=30070, room_passed_count=4)
        op_d, _, _ = engine.open_choice_event(
            s_dir, 302, cross_run_context=nat_t._zero_cross_run_context())
        bt_d, _, _ = engine.choose_choice_event(
            op_d, op_d['pending']['revision'], 300701,
            cross_run_context=nat_t._zero_cross_run_context())
        fg_d, id_d = engine.prepare_battle(
            bt_d, battle_type=78, destination=302, battle_times=1, bid=100033, attempt=1)
        won_d, _, _ = engine.apply_battle_result(fg_d, id_d, 1, None)
        won_d_snap = deepcopy(won_d)

        def dir_fn(tape_obj):
            source = preparation.RunDecisions(tape_obj)
            return engine.resolve_configured_event_battle(
                won_d, choices=list(_RARE1_PROGRAMS[:3]),
                finish_gain=source, mechanism_choices=source, finish_intent=source,
                cross_run_context=nat_t._zero_cross_run_context())

        t_dir = random_rules.Tape(rng=random.Random(701))
        res_dir, dir_eff, dir_frames = dir_fn(t_dir)
        self.assertEqual(won_d, won_d_snap)
        self.assertEqual(self.cold_replay(dir_fn, t_dir), (res_dir, dir_eff, dir_frames))
        self.assertEqual(len(t_dir.tokens), 1)
        gain_val = res_dir['pending']['payload']['step_gain']
        self.assertIs(type(gain_val), int)
        self.assertIn(gain_val, range(10, 16))
        exp_dir = engine.resolve_configured_event_battle(
            won_d, choices=list(_RARE1_PROGRAMS[:3]), finish_gain=gain_val,
            cross_run_context=nat_t._zero_cross_run_context())
        self.assertEqual(exp_dir, (res_dir, dir_eff, dir_frames))

        # 5) Legacy resolve_event_battle (30070 -> 300701 -> reward_mode=='program') resolves finish_gain after choices.
        leg_s = nat_t.NaturalRunDriver(nat_t._load_codec()).start({302: {'node_type': 7, 'param': 30070}})
        for nid in (102, 201):
            node = next(n for n in leg_s['nodes'] if n['node_id'] == nid)
            node['state'] = 3
            for peer in leg_s['nodes']:
                if peer['col'] == node['col'] and peer['node_id'] != nid:
                    peer['state'] = 2
        next(n for n in leg_s['nodes'] if n['node_id'] == 302)['state'] = 0
        leg_op, _, _ = engine.open_choice_event(leg_s, 302, cross_run_context=nat_t._zero_cross_run_context())
        leg_bt, _, _ = engine.choose_choice_event(
            leg_op, leg_op['pending']['revision'], 300701,
            cross_run_context=nat_t._zero_cross_run_context())
        leg_fg, leg_id = engine.prepare_battle(
            leg_bt, battle_type=78, destination=302, battle_times=1, bid=100034, attempt=1)
        leg_won, _, _ = engine.apply_battle_result(leg_fg, leg_id, 1, None)
        t_leg = random_rules.Tape(rng=random.Random(702))
        d_leg = preparation.RunDecisions(t_leg)
        leg_res, _, _ = engine.resolve_event_battle(
            leg_won, choices=list(_RARE1_PROGRAMS[:3]),
            finish_gain=d_leg, mechanism_choices=d_leg, finish_intent=d_leg,
            cross_run_context=nat_t._zero_cross_run_context())
        self.assertEqual(len(t_leg.tokens), 1)
        self.assertIn(leg_res['pending']['payload']['step_gain'], range(10, 16))

    def test_tampered_tokens_bad_domains_and_input_errors_zero_mutation_and_zero_draws(self):
        base = _configure_active_floor1(
            unlocked_tech=(), node_param=10020,
            room_passed_count=4, attrs1=10, attrs20=100)
        _install_gift_and_upgrade_relics(base, treasures=(), gift=False, upgrade=True)
        opened, _, _ = engine.open_choice_event(
            base, 302, cross_run_context=nat_t._zero_cross_run_context())
        event_intent = {'treasures': {'1002012': [_RARE1_PROGRAMS[0]]}}

        # Valid run produces 2 tokens (step_gain + upgrade_target) which we then corrupt.
        good_tape = random_rules.Tape(rng=random.Random(800))
        good_src = preparation.RunDecisions(good_tape)
        engine.choose_choice_event(
            opened, opened['pending']['revision'], 100201,
            event_intent=event_intent, cross_run_context=nat_t._zero_cross_run_context(),
            finish_gain=good_src, mechanism_choices=good_src, finish_intent=good_src)
        valid_tokens = deepcopy(good_tape.tokens)
        self.assertEqual(len(valid_tokens), 2)
        opened_before = deepcopy(opened)

        # Truncated, wrong-hash, out-of-range, and trailing-extra token tapes must all fail closed.
        truncated = random_rules.Tape(tokens=valid_tokens[:-1])
        with self.assertRaises(ValueError):
            src = preparation.RunDecisions(truncated)
            engine.choose_choice_event(
                opened, opened['pending']['revision'], 100201,
                event_intent=event_intent, cross_run_context=nat_t._zero_cross_run_context(),
                finish_gain=src, mechanism_choices=src, finish_intent=src)
        self.assertEqual(opened, opened_before)

        bad_hash = deepcopy(valid_tokens)
        bad_hash[1][0] = '0' * 64
        with self.assertRaises(ValueError):
            src = preparation.RunDecisions(random_rules.Tape(tokens=bad_hash))
            engine.choose_choice_event(
                opened, opened['pending']['revision'], 100201,
                event_intent=event_intent, cross_run_context=nat_t._zero_cross_run_context(),
                finish_gain=src, mechanism_choices=src, finish_intent=src)
        self.assertEqual(opened, opened_before)

        out_of_range = deepcopy(valid_tokens)
        out_of_range[0][2] = 99
        with self.assertRaises(ValueError):
            src = preparation.RunDecisions(random_rules.Tape(tokens=out_of_range))
            engine.choose_choice_event(
                opened, opened['pending']['revision'], 100201,
                event_intent=event_intent, cross_run_context=nat_t._zero_cross_run_context(),
                finish_gain=src, mechanism_choices=src, finish_intent=src)
        self.assertEqual(opened, opened_before)

        with_extra = random_rules.Tape(tokens=valid_tokens + [['deadbeef' * 8, 5, 1]])
        src = preparation.RunDecisions(with_extra)
        engine.choose_choice_event(
            opened, opened['pending']['revision'], 100201,
            event_intent=event_intent, cross_run_context=nat_t._zero_cross_run_context(),
            finish_gain=src, mechanism_choices=src, finish_intent=src)
        with self.assertRaises(ValueError):
            with_extra.finish()

        # Invalid collection / bad revision / bad explicit choices fail BEFORE consuming any RunDecisions draw.
        fresh_tape = random_rules.Tape()
        fresh_src = preparation.RunDecisions(fresh_tape)
        with self.assertRaises(ValueError):
            engine.choose_choice_event(
                opened, opened['pending']['revision'], 100201,
                event_intent=event_intent, cross_run_context=nat_t._zero_cross_run_context(),
                finish_gain=fresh_src, mechanism_choices=fresh_src,
                collection=[True], finish_intent=fresh_src)
        self.assertEqual(fresh_tape.tokens, [])
        self.assertEqual(opened, opened_before)

        with self.assertRaises(ValueError):
            engine.choose_choice_event(
                opened, opened['pending']['revision'] + 99, 100201,
                event_intent=event_intent, cross_run_context=nat_t._zero_cross_run_context(),
                finish_gain=fresh_src, mechanism_choices=fresh_src, finish_intent=fresh_src)
        self.assertEqual(fresh_tape.tokens, [])
        self.assertEqual(opened, opened_before)

        # resolve_configured_event_battle with invalid choices must NOT draw step_gain.
        s_dir = _configure_active_floor1(unlocked_tech=(), node_param=30070, room_passed_count=4)
        op_d, _, _ = engine.open_choice_event(s_dir, 302, cross_run_context=nat_t._zero_cross_run_context())
        bt_d, _, _ = engine.choose_choice_event(op_d, op_d['pending']['revision'], 300701,
                                                cross_run_context=nat_t._zero_cross_run_context())
        fg_d, id_d = engine.prepare_battle(bt_d, battle_type=78, destination=302, battle_times=1, bid=100041, attempt=1)
        won_d, _, _ = engine.apply_battle_result(fg_d, id_d, 1, None)
        won_snap = deepcopy(won_d)
        with self.assertRaises(ValueError):
            engine.resolve_configured_event_battle(
                won_d, choices=[9999999, 9999998, 9999997],
                finish_gain=fresh_src, mechanism_choices=fresh_src, finish_intent=fresh_src,
                cross_run_context=nat_t._zero_cross_run_context())
        self.assertEqual(fresh_tape.tokens, [])
        self.assertEqual(won_d, won_snap)


if __name__ == '__main__':
    unittest.main()
