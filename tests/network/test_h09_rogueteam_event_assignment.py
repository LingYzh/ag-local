"""Tests for bounded runtime assignment of the 37 Rogue choice events (`node_type == 7`).

Note: BattleReport results used here are synthetic server-reducer automation
fixtures, not live native-client or battle-server captures.
"""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import random
import unittest
from unittest.mock import patch

from v5_server.business import (
    h09_rogueteam as rt,
    h09_rogueteam_active as act,
    h09_rogueteam_event_data as ed,
    h09_rogueteam_events as ev,
    h09_rogueteam_preparation as preparation,
    h09_rogueteam_random as random_rules,
    h09_rogueteam_rules as rules,
)
from v5_server.network.codec import Codec
from tests.network import (
    test_h09_rogueteam_configured_run as configured,
    test_h09_rogueteam_deferred_choices as deferred_t,
    test_h09_rogueteam_natural_run as nat_t,
    test_h09_rogueteam_stage_overrides as stage_t,
    test_h09_rogueteam_story_routes as story_t,
)


def _node(state, node_id):
    return next(node for node in state['nodes'] if node['node_id'] == node_id)


def _cold(state):
    return nat_t._json_cold_roundtrip(state)


def _forbid_rng_cm():
    def _boom(*_args, **_kwargs):
        raise AssertionError('unexpected RNG access during cold replay or zero-draw path')

    return patch.multiple(
        random_rules,
        SystemRandom=_boom,
    )


def _forbid_stdlib_rng_cm():
    def _boom(*_args, **_kwargs):
        raise AssertionError('unexpected stdlib RNG access during cold replay')

    return patch.multiple(
        'random.Random',
        randint=_boom,
        choice=_boom,
        sample=_boom,
        random=_boom,
        randrange=_boom,
    )


def _resolve_bound_choice_event(state, target, option_ids, *, tape_seed=1, collection=frozenset()):
    """Open `target` and execute `option_ids` using explicit or Tape-backed deferred choices."""
    opened, _, frames = rt.open_choice_event(
        state, target, cross_run_context=nat_t._zero_cross_run_context(),
    )
    current = opened
    all_frames = list(frames)
    idx = 0
    rng = random.Random(tape_seed)
    while current.get('pending') is not None:
        pend = current['pending']
        if pend['kind'] == 'mechanism':
            pick = pend['payload']['candidates'][0]
            nxt, _, f_m = rt.claim_threshold_mechanism(
                current, pend['revision'], pick, collection,
            )
            all_frames.extend(f_m)
            current = nxt
            continue
        assert pend['kind'] == 'event', pend
        opts = pend['payload']['options']
        if opts:
            opt = option_ids[idx] if idx < len(option_ids) else opts[0]
            idx += 1
        else:
            opt = 0
        tape = random_rules.Tape(rng=rng)
        dec = preparation.RunDecisions(tape)
        intent = ev.build_event_intent(current, opt, rng=rng) if opt else None
        nxt, _, f_c = rt.choose_choice_event(
            current,
            pend['revision'],
            opt,
            event_intent=intent,
            cross_run_context=nat_t._zero_cross_run_context(),
            finish_gain=dec,
            mechanism_choices=dec,
            collection=collection,
            finish_intent=dec,
        )
        all_frames.extend(f_c)
        current = nxt
    return current, all_frames


class RogueEventAssignmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = Path(nat_t._SCHEMA_PATH).read_bytes()
        cls.codec = Codec(raw, hashlib.sha256(raw).hexdigest())

    def _preflight(self, frames, seq=1):
        checked = rt.preflight_frames(self.codec, frames, seq)
        self.assertEqual(len(checked), len(frames))
        return seq + len(checked)

    def _configured_floor1_at_col3(self, *, col3_param=10010, col4_param=10010):
        drv = configured._ConfiguredStoryDriver(self.codec, seed=20261114)
        floor1 = {
            302: {'node_type': 7, 'param': col3_param},
            401: {'node_type': 7, 'param': col4_param},
            502: {'node_type': 7, 'param': 10020},
        }
        drv.start(floor1)
        drv.enter_and_win_battle(102, step_gain=10)
        drv.enter_and_win_battle(203, step_gain=10)
        return drv

    def test_rules_hashes_and_slot_bounds(self):
        prep_digest = hashlib.sha256(
            json.dumps(preparation.RULES_DOCUMENT, sort_keys=True, separators=(',', ':')).encode('utf-8')
        ).hexdigest()
        rules_digest = hashlib.sha256(
            json.dumps(rules.RULES_DOCUMENT, sort_keys=True, separators=(',', ':')).encode('utf-8')
        ).hexdigest()
        self.assertEqual(preparation.RULES_SHA256, prep_digest)
        self.assertEqual(rules.RULES_SHA256, rules_digest)
        self.assertIn('event_assignment', preparation.RULES_DOCUMENT)
        self.assertIn('event_assignment_policy', rules.RULES_DOCUMENT)
        self.assertEqual(ev.MAX_ASSIGNED_NODES, 42)
        total_slots = sum(len(slots) for slots in ev.CHOICE_NODE_SLOTS_BY_FLOOR.values())
        self.assertEqual(total_slots, 20)
        self.assertLessEqual(total_slots, ev.MAX_ASSIGNED_NODES)

    def test_prepare_and_assign_follow_frozen_apc_cur_unseen_and_exhausted_rules_with_cold_replay(self):
        drv = self._configured_floor1_at_col3()
        state = drv.state

        # 1) Unentered initial `cur` (10010) is preserved with ZERO Tape draws.
        snap = deepcopy(state)
        t_zero = random_rules.Tape()
        with _forbid_rng_cm(), _forbid_stdlib_rng_cm():
            chosen_cur = preparation.prepare_choice_event_assignment(state, 302, t_zero)
        self.assertEqual(chosen_cur, 10010)
        self.assertEqual(t_zero.tokens, [])
        self.assertEqual(state, snap)

        # Trying to bind any root != cur when cur is unseen must fail atomically.
        for bad_root in (10020, 30050):
            with self.subTest(bad_root=bad_root):
                with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
                    rt.assign_choice_event(state, 302, bad_root)
                self.assertEqual(state, snap)

        # Assigning cur registers exact key without mutating input state or recording entered_events.
        bound_302 = rt.assign_choice_event(state, 302, 10010)
        self.assertEqual(state, snap)
        self.assertIsNot(bound_302, state)
        self.assertEqual(bound_302['event_runtime']['assigned_nodes'], {'1:0:302': 10010})
        self.assertEqual(bound_302['event_runtime']['entered_events'], [])
        self.assertEqual(_node(bound_302, 302)['param'], 10010)
        act.validate_active(_cold(bound_302))
        self._preflight(rt.initialization_notifications({'active': _cold(bound_302)}))

        # Resolving 302 records 10010 (and jump 10011) into entered_events, advancing selection to 401.
        after_302, frames = _resolve_bound_choice_event(bound_302, 302, [100101])
        self._preflight(frames)
        self.assertIn(10010, after_302['event_runtime']['entered_events'])
        self.assertEqual(_node(after_302, 302)['state'], 3)
        self.assertEqual(_node(after_302, 401)['param'], 10010)

        # 2) Node 401 initial `cur=10010` IS in entered_events -> samples unseen 37-pool roots.
        before_401 = deepcopy(after_302)
        seen_before = set(after_302['event_runtime']['entered_events'])
        t_live = random_rules.Tape(rng=random.Random(20261114))
        picked_401 = preparation.prepare_choice_event_assignment(after_302, 401, t_live)
        self.assertEqual(after_302, before_401)
        self.assertEqual(len(t_live.tokens), 1)
        self.assertIn(picked_401, ed.CHOICE_EVENT_POOL)
        self.assertNotIn(picked_401, seen_before)

        # Cold replay with Tape(tokens=...) consumes ZERO external RNG and matches live draw.
        with _forbid_rng_cm(), _forbid_stdlib_rng_cm():
            replayed_401 = preparation.prepare_choice_event_assignment(
                _cold(after_302), 401, random_rules.Tape(tokens=t_live.tokens),
            )
        self.assertEqual(replayed_401, picked_401)

        # Forged assign with already-entered 10010 while unseen roots remain must fail atomically.
        with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
            rt.assign_choice_event(after_302, 401, 10010)
        self.assertEqual(after_302, before_401)

        # Assigning any unseen root (even cross-floor 30050) binds 1:0:401 without adding entered_events.
        bound_401 = rt.assign_choice_event(after_302, 401, 30050)
        self.assertEqual(after_302, before_401)
        self.assertEqual(bound_401['event_runtime']['assigned_nodes'], {
            '1:0:302': 10010,
            '1:0:401': 30050,
        })
        self.assertEqual(
            bound_401['event_runtime']['entered_events'],
            after_302['event_runtime']['entered_events'],
        )
        self.assertEqual(_node(bound_401, 401)['param'], 30050)
        act.validate_active(_cold(bound_401))

        # 3) Exhausted all 37 CHOICE_EVENT_POOL roots -> fallback to full 37-pool draw + cold replay.
        exhausted = deepcopy(after_302)
        exhausted['event_runtime']['entered_events'] = list(ed.CHOICE_EVENT_POOL)
        exhausted_snap = deepcopy(exhausted)
        t_ex_live = random_rules.Tape(rng=random.Random(77))
        picked_ex = preparation.prepare_choice_event_assignment(exhausted, 401, t_ex_live)
        self.assertEqual(exhausted, exhausted_snap)
        self.assertEqual(len(t_ex_live.tokens), 1)
        self.assertEqual(t_ex_live.tokens[0][1], len(ed.CHOICE_EVENT_POOL))
        self.assertIn(picked_ex, ed.CHOICE_EVENT_POOL)
        with _forbid_rng_cm(), _forbid_stdlib_rng_cm():
            replayed_ex = preparation.prepare_choice_event_assignment(
                _cold(exhausted), 401, random_rules.Tape(tokens=t_ex_live.tokens),
            )
        self.assertEqual(replayed_ex, picked_ex)
        # Fallback allows re-assigning an already-entered root such as 10010.
        bound_ex = rt.assign_choice_event(exhausted, 401, 10010)
        self.assertEqual(bound_ex['event_runtime']['assigned_nodes']['1:0:401'], 10010)
        act.validate_active(_cold(bound_ex))

        # Failed prepare / assign never mutates state or tape.
        for bad_tape in (None, random.Random(1), [], 'tape'):
            with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
                preparation.prepare_choice_event_assignment(after_302, 401, bad_tape)
        self.assertEqual(after_302, before_401)
        bad_empty_tape = random_rules.Tape(tokens=[])
        with self.assertRaisesRegex(ValueError, 'rogue-random-tape-exhausted'):
            preparation.prepare_choice_event_assignment(after_302, 401, bad_empty_tape)
        self.assertEqual(after_302, before_401)

    def test_idempotent_reuse_jump_and_active_pending_or_nonselectable_guards(self):
        drv = self._configured_floor1_at_col3()
        bound = rt.assign_choice_event(drv.state, 302, 10010)

        # Idempotent same-root reuse returns equal candidate with zero fact changes.
        before_idem = deepcopy(bound)
        idem = rt.assign_choice_event(bound, 302, 10010)
        self.assertEqual(idem, before_idem)
        self.assertIsNot(idem, bound)

        # Prepare on already-bound node uses zero Tape draws.
        t_zero = random_rules.Tape()
        with _forbid_rng_cm(), _forbid_stdlib_rng_cm():
            self.assertEqual(preparation.prepare_choice_event_assignment(bound, 302, t_zero), 10010)
        self.assertEqual(t_zero.tokens, [])

        # Rebinding bound node to another root is strictly rejected.
        with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-reassigned'):
            rt.assign_choice_event(bound, 302, 10020)
        self.assertEqual(bound, before_idem)

        # Open 302 -> active event pending: prepare keeps root at 0 draws, assign rejects re-open.
        opened, _, _ = rt.open_choice_event(
            bound, 302, cross_run_context=nat_t._zero_cross_run_context(),
        )
        t_open = random_rules.Tape()
        with _forbid_rng_cm(), _forbid_stdlib_rng_cm():
            self.assertEqual(preparation.prepare_choice_event_assignment(opened, 302, t_open), 10010)
        self.assertEqual(t_open.tokens, [])
        opened_snap = deepcopy(opened)
        with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
            rt.assign_choice_event(opened, 302, 10010)
        self.assertEqual(opened, opened_snap)

        # Jump option 100101 -> intermediate 10011 retains node 302 bound to root 10010 without reassign.
        jumped, _, _ = rt.choose_choice_event(
            opened, opened['pending']['revision'], 100101,
            cross_run_context=nat_t._zero_cross_run_context(),
        )
        self.assertEqual(jumped['pending']['kind'], 'event')
        self.assertEqual(jumped['pending']['payload']['event_id'], 10011)
        self.assertEqual(_node(jumped, 302)['param'], 10010)
        self.assertEqual(jumped['event_runtime']['assigned_nodes'], {'1:0:302': 10010})
        self.assertEqual(jumped['event_runtime']['entered_events'], [10010, 10011])
        with _forbid_rng_cm(), _forbid_stdlib_rng_cm():
            self.assertEqual(
                preparation.prepare_choice_event_assignment(jumped, 302, random_rules.Tape(tokens=[])),
                10010,
            )
        with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
            rt.assign_choice_event(jumped, 302, 10010)

        # Close 302 cleanly -> completed 302 (state=3), skipped 304 (state=2), non-adjacent 502 (state=0) rejected.
        closed, _, _ = rt.choose_choice_event(
            jumped, jumped['pending']['revision'], 0,
            cross_run_context=nat_t._zero_cross_run_context(),
            finish_gain=10,
        )
        self.assertEqual(_node(closed, 302)['state'], 3)
        self.assertEqual(_node(closed, 304)['state'], 2)
        for bad_target, err_pat in (
            (0, 'rogue-event-assignment-invalid'),
            (102, 'rogue-event-assignment-invalid'),
            (203, 'rogue-event-assignment-invalid'),
            (302, 'rogue-node-selection-invalid'),
            (304, 'rogue-node-selection-invalid'),
            (502, 'rogue-node-selection-invalid'),
            (603, 'rogue-event-assignment-invalid'),
            (703, 'rogue-event-assignment-invalid'),
            (999999, 'rogue-event-assignment-invalid'),
        ):
            with self.subTest(bad_target=bad_target):
                bad_snap = deepcopy(closed)
                with self.assertRaisesRegex(ValueError, err_pat):
                    preparation.prepare_choice_event_assignment(closed, bad_target, random_rules.Tape())
                with self.assertRaisesRegex(ValueError, err_pat):
                    rt.assign_choice_event(closed, bad_target, 10020)
                self.assertEqual(closed, bad_snap)

    def test_event_battle_pending_defeat_retry_win_and_reward_pending_guards(self):
        # Resolve 302 with 30070? Start Floor 1 with 10010 entered via 302, then bind cross-floor 30050 on 401.
        drv = self._configured_floor1_at_col3()
        s_302 = rt.assign_choice_event(drv.state, 302, 10010)
        s_after_302, _ = _resolve_bound_choice_event(s_302, 302, [100101])
        # 30050 is NOT in Floor 1 pool 7001, yet legally assignable at 401 once cur=10010 is entered.
        self.assertNotIn(30050, rt.FLOOR_ROOMS['7001']['params'])
        bound_401 = rt.assign_choice_event(s_after_302, 401, 30050)
        opened, _, frames_op = rt.open_choice_event(
            bound_401, 401, cross_run_context=nat_t._zero_cross_run_context(),
        )
        seq = self._preflight(frames_op)
        battle_state, _, frames_bt = rt.choose_choice_event(
            opened, opened['pending']['revision'], 300501,
            cross_run_context=nat_t._zero_cross_run_context(),
        )
        seq = self._preflight(frames_bt, seq)
        self.assertEqual(battle_state['pending']['kind'], 'battle')
        self.assertEqual(battle_state['pending']['payload']['original_node_param'], 30050)
        self.assertEqual(_node(battle_state, 401)['param'], 4101101)
        self.assertEqual(battle_state['event_runtime']['assigned_nodes']['1:0:401'], 30050)
        act.validate_active(_cold(battle_state))
        seq = self._preflight(rt.initialization_notifications({'active': _cold(battle_state)}), seq)

        # Prepare battle attempt -> active battle_attempt blocks assign and prepare.
        prep_loss, id_loss = rt.prepare_battle(
            battle_state, battle_type=78, destination=401, battle_times=1,
            bid=101, attempt=battle_state['next_attempt'],
        )
        with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
            preparation.prepare_choice_event_assignment(prep_loss, 401, random_rules.Tape())

        # Defeat retains pending['kind']=='battle' without re-opening or second Tape draw.
        after_loss, _, frames_l = rt.apply_battle_result(prep_loss, id_loss, 2, None)
        seq = self._preflight(frames_l, seq)
        self.assertIsNone(after_loss['battle_attempt'])
        self.assertEqual(after_loss['pending']['kind'], 'battle')
        with _forbid_rng_cm(), _forbid_stdlib_rng_cm():
            self.assertEqual(
                preparation.prepare_choice_event_assignment(after_loss, 401, random_rules.Tape(tokens=[])),
                30050,
            )
        after_loss_snap = deepcopy(after_loss)
        with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
            rt.assign_choice_event(after_loss, 401, 30050)
        self.assertEqual(after_loss, after_loss_snap)

        # Retry battle & win -> resolve trailing event -> restored original param 30050 cleanly closes room.
        prep_win, id_win = rt.prepare_battle(
            after_loss, battle_type=78, destination=401, battle_times=1,
            bid=102, attempt=after_loss['next_attempt'],
        )
        won, _, frames_w = rt.apply_battle_result(prep_win, id_win, 1, None)
        seq = self._preflight(frames_w, seq)
        with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
            preparation.prepare_choice_event_assignment(won, 401, random_rules.Tape())

        t_res = random_rules.Tape()
        d_res = preparation.RunDecisions(t_res)
        resumed, _, frames_r = rt.resolve_configured_event_battle(
            won, finish_gain=d_res, mechanism_choices=d_res, finish_intent=d_res,
            cross_run_context=nat_t._zero_cross_run_context(),
        )
        seq = self._preflight(frames_r, seq)
        self.assertEqual(t_res.tokens, [])
        self.assertEqual(resumed['pending']['kind'], 'event')
        self.assertEqual(resumed['pending']['payload']['event_id'], 30051)
        self.assertEqual(_node(resumed, 401)['param'], 30050)
        resumed_step2, _, frames_f1 = rt.choose_choice_event(
            resumed, resumed['pending']['revision'], 300512,
            cross_run_context=nat_t._zero_cross_run_context(),
        )
        seq = self._preflight(frames_f1, seq)
        d_fin = preparation.RunDecisions(random_rules.Tape(rng=random.Random(30051)))
        finished, _, frames_f2 = rt.choose_choice_event(
            resumed_step2, resumed_step2['pending']['revision'], 0,
            cross_run_context=nat_t._zero_cross_run_context(),
            finish_gain=d_fin, mechanism_choices=d_fin, finish_intent=d_fin,
        )
        self._preflight(frames_f2, seq)
        self.assertIsNone(finished['pending'])
        self.assertEqual(_node(finished, 401)['state'], 3)
        self.assertEqual(_node(finished, 401)['param'], 30050)
        act.validate_active(_cold(finished))

        # Pending reward state (30070 -> 300701 -> reward) also returns bound root with 0 draws and rejects assign.
        rew_base = deferred_t._configure_active_floor1(node_param=30070)
        rew_bound = rt.assign_choice_event(rew_base, 302, 30070)
        op_rw, _, _ = rt.open_choice_event(rew_bound, 302, cross_run_context=nat_t._zero_cross_run_context())
        bt_rw, _, _ = rt.choose_choice_event(
            op_rw, op_rw['pending']['revision'], 300701,
            cross_run_context=nat_t._zero_cross_run_context(),
        )
        fg_rw, id_rw = rt.prepare_battle(bt_rw, battle_type=78, destination=302, battle_times=1, bid=201, attempt=1)
        won_rw, _, _ = rt.apply_battle_result(fg_rw, id_rw, 1, None)
        rew_state, _, _ = rt.resolve_configured_event_battle(
            won_rw,
            choices=list(deferred_t._RARE1_PROGRAMS[:3]),
            finish_gain=10,
            cross_run_context=nat_t._zero_cross_run_context(),
        )
        self.assertEqual(rew_state['pending']['kind'], 'reward')
        with _forbid_rng_cm(), _forbid_stdlib_rng_cm():
            self.assertEqual(
                preparation.prepare_choice_event_assignment(rew_state, 302, random_rules.Tape(tokens=[])),
                30070,
            )
        with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
            rt.assign_choice_event(rew_state, 302, 30070)

    def test_floor2_cross_floor_root_preserved_across_relay_and_silenced_stage_overrides(self):
        # 1) Cross-floor 10010 bound on Floor 2 node 302 survives main -> relay -> main -> post-relay 502 bind.
        drv = configured._ConfiguredStoryDriver(self.codec, seed=20261114)
        drv.start({
            302: {'node_type': 7, 'param': 10050},
            401: {'node_type': 7, 'param': 10050},
            502: {'node_type': 7, 'param': 10050},
        })
        drv.enter_and_win_battle(102, step_gain=10)
        drv.enter_and_win_battle(203, step_gain=10)
        drv.resolve_choice_event(302, [100503], finish_gain=10)
        drv.resolve_choice_event(401, [100503], finish_gain=10)
        drv.resolve_choice_event(502, [100503], finish_gain=10)
        drv.visit_shop(603, step_gain=10, buy_indices=())
        drv.enter_and_win_battle(703, step_gain=10)

        floor2_choices = nat_t._build_floor_choices(2, overrides={
            302: {'node_type': 7, 'param': 10050},
            502: {'node_type': 7, 'param': 10050},
        })
        drv.state = rt.advance_floor(drv.state, rt.floor_intent(2, floor2_choices))
        drv.preflight(rt.next_floor_notifications(drv.state))
        drv.enter_and_win_battle(102, step_gain=10, mechanism_choices=drv.available_mechanism_choices())
        drv.enter_and_win_battle(203, step_gain=10, mechanism_choices=drv.available_mechanism_choices())

        # Bind cross-floor 10010 (not in Floor 2 pool 7002) onto selectable 302 BEFORE relay at 403.
        self.assertNotIn(10010, rt.FLOOR_ROOMS['7002']['params'])
        drv.state = rt.assign_choice_event(drv.state, 302, 10010)
        self.assertEqual(drv.state['event_runtime']['assigned_nodes'], {'2:0:302': 10010})
        act.validate_active(_cold(drv.state))
        after_302, frames_302 = _resolve_bound_choice_event(drv.state, 302, [100101])
        drv.preflight(frames_302)
        drv.state = after_302

        # Enter relay from 403 without losing or invalidating '2:0:302': 10010.
        drv.resolve_story_event(403, [600202, 600221])
        self.assertTrue(drv.state['hidden'])
        self.assertEqual(drv.state['event_runtime']['assigned_nodes'], {'2:0:302': 10010})
        self.assertEqual(next(n for n in drv.state['other_nodes'] if n['node_id'] == 302)['param'], 10010)
        # Relay island node itself cannot be assigned (hidden=True, node_type=8).
        relay_id = drv.state['nodes'][0]['node_id']
        with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
            rt.assign_choice_event(drv.state, relay_id, 10010)
        act.validate_active(_cold(drv.state))
        act.cold_render_metadata({'active': _cold(drv.state)})

        # Complete relay and return to main Floor 2 map -> '2:0:302' binding remains intact.
        drv.resolve_story_event(relay_id, [600301, 600401, 600411, 600421])
        self.assertFalse(drv.state['hidden'])
        self.assertEqual(drv.state['event_runtime']['assigned_nodes'], {'2:0:302': 10010})
        self.assertEqual(_node(drv.state, 302)['param'], 10010)
        act.validate_active(_cold(drv.state))
        drv.preflight(rt.initialization_notifications({'active': _cold(drv.state)}))

        # Bind & resolve post-relay selectable 502 with another cross-floor root 10020 (not in 7002).
        self.assertNotIn(10020, rt.FLOOR_ROOMS['7002']['params'])
        drv.state = rt.assign_choice_event(drv.state, 502, 10020)
        after_502, frames_502 = _resolve_bound_choice_event(drv.state, 502, [100201])
        drv.preflight(frames_502)
        self.assertEqual(_node(after_502, 502)['state'], 3)
        self.assertEqual(
            after_502['event_runtime']['assigned_nodes'],
            {'2:0:302': 10010, '2:0:502': 10020},
        )
        act.validate_active(_cold(after_502))

        # 2) Post-relay Floor 2 assigned event battle (30070 -> 300701) + silence (1310046)
        # and piggy (1310056) + cross-floor 10020 coexistence.
        override_drv = stage_t._ConfiguredStoryOverrideDriver(self.codec, seed=20261115)
        elite_stage = 4102202
        norm_stage = rt.FLOOR_ROOMS['1002']['params'][0]
        override_drv.advance_to_floor2_post_relay(
            {
                302: {'node_type': 7, 'param': 10080},
                502: {'node_type': 7, 'param': 10080},
                504: {'node_type': 2, 'param': elite_stage},
            },
            floor2_elite_relic=1310046,
        )
        # Bind 502 to battle event 30070 (cur=10080 already entered at 302), while 504 holds silence 1310046.
        bound_f2 = rt.assign_choice_event(override_drv.state, 502, 30070)

        # Fork A: Silence 504 coexists cleanly alongside bound '2:0:502': 30070 across win & cold validate.
        silenced_drv = stage_t._ConfiguredStoryOverrideDriver(self.codec, seed=20261115)
        silenced_drv.state = deepcopy(bound_f2)
        silenced_504 = rt.select_battle_node(silenced_drv.state, 504)
        self.assertEqual(silenced_504['event_runtime']['assigned_nodes'], {'2:0:502': 30070})
        self.assertEqual(silenced_504['effect_runtime']['silenced_nodes']['504']['effective_stage'], 4101101)
        act.validate_active(_cold(silenced_504))
        silenced_drv.preflight(rt.initialization_notifications({'active': _cold(silenced_504)}))
        silenced_drv.fight_configured_node(504, branch='program', quality=2)
        self.assertEqual(silenced_drv.state['event_runtime']['assigned_nodes'], {'2:0:502': 30070})
        act.validate_active(_cold(silenced_drv.state))

        # Fork B: Open bound 502 (30070 -> 300701), lose once, retry & win -> claim reward.
        override_drv.state = bound_f2
        op_f2, _, f_op2 = rt.open_choice_event(
            override_drv.state, 502, cross_run_context=nat_t._zero_cross_run_context(),
        )
        override_drv.preflight(f_op2)
        bt_f2, _, f_b2 = rt.choose_choice_event(
            op_f2, op_f2['pending']['revision'], 300701,
            cross_run_context=nat_t._zero_cross_run_context(),
        )
        override_drv.preflight(f_b2)
        self.assertEqual(bt_f2['pending']['kind'], 'battle')
        self.assertEqual(bt_f2['pending']['payload']['original_node_param'], 30070)
        self.assertEqual(_node(bt_f2, 502)['param'], 4101101)
        act.validate_active(_cold(bt_f2))
        act.cold_render_metadata({'active': _cold(bt_f2)})
        override_drv.preflight(rt.initialization_notifications({'active': _cold(bt_f2)}))

        p_loss, i_loss = rt.prepare_battle(
            bt_f2, battle_type=78, destination=502, battle_times=1,
            bid=91001, attempt=bt_f2['next_attempt'],
        )
        lost_f2, _, fl_2 = rt.apply_battle_result(p_loss, i_loss, 2, None)
        override_drv.preflight(fl_2)
        with _forbid_rng_cm(), _forbid_stdlib_rng_cm():
            self.assertEqual(
                preparation.prepare_choice_event_assignment(lost_f2, 502, random_rules.Tape(tokens=[])),
                30070,
            )
        p_win, i_win = rt.prepare_battle(
            lost_f2, battle_type=78, destination=502, battle_times=1,
            bid=91002, attempt=lost_f2['next_attempt'],
        )
        won_f2, _, fw_2 = rt.apply_battle_result(p_win, i_win, 1, None)
        override_drv.preflight(fw_2)
        owned_p = {row['id'] for row in won_f2['treasures']}
        picks_f2 = [pid for pid in rt.ALL_PROGRAM_IDS if pid not in owned_p][:3]
        t_eb = random_rules.Tape(rng=random.Random(30070))
        d_eb = preparation.RunDecisions(t_eb)
        rew_f2, _, fr_2 = rt.resolve_configured_event_battle(
            won_f2,
            choices=picks_f2,
            finish_gain=d_eb,
            mechanism_choices=d_eb,
            finish_intent=d_eb,
            cross_run_context=nat_t._zero_cross_run_context(),
        )
        override_drv.preflight(fr_2)
        self.assertEqual(len(t_eb.tokens), 1)
        self.assertEqual(_node(rew_f2, 502)['param'], 30070)
        override_drv.state = rew_f2
        override_drv._drain()
        self.assertEqual(_node(override_drv.state, 502)['state'], 3)
        self.assertEqual(override_drv.state['event_runtime']['assigned_nodes'], {'2:0:502': 30070})
        act.validate_active(_cold(override_drv.state))

        # Fork C: Post-relay piggy (1310056) on Floor 2 col5=normal coexists with cross-floor '2:0:502': 10020.
        piggy_drv = stage_t._ConfiguredStoryOverrideDriver(self.codec, seed=20261116)
        piggy_drv.advance_to_floor2_post_relay(
            {
                302: {'node_type': 7, 'param': 10080},
                502: {'node_type': 7, 'param': 10080},
                504: {'node_type': 1, 'param': norm_stage},
            },
            floor2_elite_relic=1310056,
        )
        piggy_drv.state = rt.assign_choice_event(piggy_drv.state, 502, 10020)
        piggy_drv.fight_configured_node(504, branch='program', quality=1, piggy_trigger=True)
        self.assertEqual(piggy_drv.state['event_runtime']['assigned_nodes'], {'2:0:502': 10020})
        act.validate_active(_cold(piggy_drv.state))

    def test_floor3_cross_floor_root_and_ending2_settlement_and_703_stage_pinning(self):
        drv = configured._ConfiguredStoryDriver(self.codec, seed=20261117)
        drv.start({302: {'node_type': 7, 'param': 10010}, 502: {'node_type': 7, 'param': 10010}})
        drv.enter_and_win_battle(102, step_gain=10)
        drv.enter_and_win_battle(203, step_gain=10)
        drv.resolve_choice_event(302, [100101], finish_gain=10)
        drv.resolve_choice_event(401, [100101], finish_gain=10)
        drv.resolve_choice_event(502, [100101], finish_gain=10)
        drv.visit_shop(603, step_gain=10, buy_indices=())
        drv.enter_and_win_battle(703, step_gain=10)

        floor2_choices = nat_t._build_floor_choices(2, overrides={
            302: {'node_type': 7, 'param': 10080},
            502: {'node_type': 7, 'param': 10080},
        })
        drv.state = rt.advance_floor(drv.state, rt.floor_intent(2, floor2_choices))
        drv.preflight(rt.next_floor_notifications(drv.state))
        drv.enter_and_win_battle(102, step_gain=15, mechanism_choices=drv.available_mechanism_choices())
        drv.enter_and_win_battle(203, step_gain=15, mechanism_choices=drv.available_mechanism_choices())
        drv.resolve_choice_room(302, 100802, finish_gain=15)
        drv.resolve_story_event(403, [600201, 600211])
        route = story_t.RogueStoryRoutesTests()
        route.codec = self.codec
        route._finish_floor2(drv)

        # Advance to Floor 3: initially 302=20070, 502=20070.
        floor3_choices = nat_t._build_floor_choices(3, overrides={
            302: {'node_type': 7, 'param': 20070},
            401: {'node_type': 7, 'param': 20070},
            502: {'node_type': 7, 'param': 20070},
        })
        drv.state = rt.advance_floor(drv.state, rt.floor_intent(3, floor3_choices))
        drv.preflight(rt.next_floor_notifications(drv.state))
        # Pre-603 Floor 3: node 703 must keep default 4103303; arbitrary Ending 2 stage is rejected.
        bad_pre603 = deepcopy(drv.state)
        _node(bad_pre603, 703)['param'] = 4103302
        self.assertFalse(rt._basic_state_valid(bad_pre603))
        with self.assertRaises(ValueError):
            act.validate_active(bad_pre603)

        drv.enter_and_win_battle(102, step_gain=15, mechanism_choices=drv.available_mechanism_choices())
        drv.enter_and_win_battle(203, step_gain=15, mechanism_choices=drv.available_mechanism_choices())
        drv.resolve_choice_room(302, 200702, finish_gain=15)
        drv.resolve_choice_room(401, 200702, finish_gain=15)

        # Assign cross-floor root 10020 (not in Floor 3 pool 7003) onto Floor 3 node 502 and resolve it.
        self.assertNotIn(10020, rt.FLOOR_ROOMS['7003']['params'])
        drv.state = rt.assign_choice_event(drv.state, 502, 10020)
        after_502, frames_502 = _resolve_bound_choice_event(drv.state, 502, [100201])
        drv.preflight(frames_502)
        drv.state = after_502

        # Resolve 603 -> Ending 2 (sets ending_id=2 and 703['param']=4103302).
        ended = drv.resolve_story_event(603, [600102])
        self.assertEqual(ended['ending_id'], 2)
        self.assertEqual(_node(ended, 703)['param'], 4103302)
        self.assertEqual(ended['event_runtime']['assigned_nodes'], {'3:0:502': 10020})
        act.validate_active(_cold(ended))
        act.cold_render_metadata({'active': _cold(ended)})
        drv.preflight(rt.initialization_notifications({'active': _cold(ended)}))

        # Wrong 703 stage under ending_id == 2 must fail main-map and active validation.
        for bad_stage in (4103303, 4103301, 4103304):
            bad_703 = deepcopy(ended)
            _node(bad_703, 703)['param'] = bad_stage
            self.assertFalse(rt._story_main_map_valid(bad_703['nodes'], state=bad_703))
            self.assertFalse(rt._basic_state_valid(bad_703))
            with self.assertRaises(ValueError):
                act.validate_active(bad_703)

        # Win Ending 2 final boss -> ending_plot -> ready_settle -> settlement with bound '3:0:502': 10020.
        sel_703 = rt.select_battle_node(ended, 703)
        team = [{'hero_id': row['hero_id'], 'temp_id': row['temp_id']} for row in sel_703['heroes']]
        prep_703, id_703 = rt.prepare_battle(
            sel_703, battle_type=78, destination=703, battle_times=1,
            bid=70301, attempt=sel_703['next_attempt'], team=team,
        )
        won, _, f_won = rt.apply_battle_result(prep_703, id_703, 1, None)
        drv.preflight(f_won)
        finished = rt.finish_configured_final_boss(won, 15, collection=drv.collection_set)
        drv.preflight(rt.final_boss_notifications(finished, before=won))
        self.assertEqual(finished['phase'], 'ending_plot')
        self.assertTrue(rt._story_ending_state_valid(_cold(finished)))
        act.validate_active(_cold(finished))
        act.cold_render_metadata({'active': _cold(finished)})

        bad_end = deepcopy(finished)
        _node(bad_end, 703)['param'] = 4103303
        self.assertFalse(rt._story_ending_state_valid(bad_end))
        with self.assertRaises(ValueError):
            act.validate_active(bad_end)

        ready = rt.confirm_configured_ending_plot(finished)
        drv.preflight(rt.ending_next_notifications(ready))
        self.assertTrue(rt._story_ending_state_valid(_cold(ready)))
        act.validate_active(_cold(ready))
        meta = deepcopy(drv.metadata)
        meta['active'] = ready
        settled, report, effect = rt.prepare_configured_story_settlement(
            meta, 1700003500, route._illustrated_collection(drv), drv.new_collection, 2,
        )
        self.assertIsNone(settled['active'])
        self.assertEqual(effect['ending_id'], 2)
        drv.preflight([(88307, report)])

    def test_negative_rejections_no_binding_wrong_key_sibling_borrow_tampering_and_max_bound(self):
        # Floor 2 base state with 10050 already entered on Floor 1, and Floor 2 302/502 = 10050.
        drv = configured._ConfiguredStoryDriver(self.codec, seed=20261118)
        drv.start({
            302: {'node_type': 7, 'param': 10050},
            401: {'node_type': 7, 'param': 10050},
            502: {'node_type': 7, 'param': 10050},
        })
        drv.enter_and_win_battle(102, step_gain=10)
        drv.enter_and_win_battle(203, step_gain=10)
        drv.resolve_choice_event(302, [100503], finish_gain=10)
        drv.resolve_choice_event(401, [100503], finish_gain=10)
        drv.resolve_choice_event(502, [100503], finish_gain=10)
        drv.visit_shop(603, step_gain=10, buy_indices=())
        drv.enter_and_win_battle(703, step_gain=10)

        f2_choices = nat_t._build_floor_choices(2, overrides={
            302: {'node_type': 7, 'param': 10050},
            502: {'node_type': 7, 'param': 10050},
        })
        f2_base = rt.advance_floor(drv.state, rt.floor_intent(2, f2_choices))
        self.assertTrue(rt._basic_state_valid(f2_base))

        # Bound state on Floor 2 node 302 = 10010 for sibling-borrow checks.
        f2_drv = deepcopy(f2_base)
        for nid in (102, 203):
            for n in f2_drv['nodes']:
                if n['node_id'] == nid:
                    n['state'] = 3
                elif n['col'] <= 2:
                    n['state'] = 2
        _node(f2_drv, 302)['state'] = 0
        f2_drv['room_passed_count'] = 9
        f2_drv['battle_passed_count'] = 6
        f2_bound_302 = rt.assign_choice_event(f2_drv, 302, 10010)

        invalid_mutations = []

        # 1) Unbound cross-floor root on Floor 2 (no assigned_nodes or empty dict).
        s_unbound_f2 = deepcopy(f2_base)
        _node(s_unbound_f2, 502)['param'] = 10010
        invalid_mutations.append(('f2_unbound_none', s_unbound_f2))

        s_unbound_f2_empty = deepcopy(s_unbound_f2)
        s_unbound_f2_empty.setdefault('event_runtime', {'chosen_options': [], 'entered_events': [], 'relic_deltas': {}})
        s_unbound_f2_empty['event_runtime']['assigned_nodes'] = {}
        invalid_mutations.append(('f2_unbound_empty_dict', s_unbound_f2_empty))

        # 2) Floor 1 with assigned_nodes present ({}) rejects unbound cross-floor root 30050.
        s_unbound_f1_opted = deepcopy(self._configured_floor1_at_col3().state)
        _node(s_unbound_f1_opted, 302)['param'] = 30050
        s_unbound_f1_opted['event_runtime'] = {
            'chosen_options': [], 'entered_events': [], 'relic_deltas': {}, 'assigned_nodes': {},
        }
        invalid_mutations.append(('f1_assigned_present_unbound', s_unbound_f1_opted))

        # 3) Sibling node borrowing: '2:0:302': 10010 + entered_events=[10010] cannot legitimize node 502=10010.
        s_sibling = deepcopy(f2_bound_302)
        s_sibling['event_runtime']['entered_events'].append(10010)
        _node(s_sibling, 502)['param'] = 10010
        invalid_mutations.append(('sibling_borrow', s_sibling))

        # 4) Wrong key forms and floor/hidden/node mismatches.
        bad_key_cases = (
            ('wrong_floor_key', {'1:0:302': 10010}, 302, 10010),
            ('leading_zero_key', {'02:0:302': 10010}, 302, 10010),
            ('hidden_one_key', {'2:1:302': 10010}, 302, 10010),
            ('story_slot_key_403', {'2:0:403': 10010}, None, None),
            ('bogus_node_key', {'2:0:999': 10010}, None, None),
            ('future_floor_key', {'3:0:302': 10010}, None, None),
            ('param_mismatch', {'2:0:302': 10010}, 302, 10080),
        )
        for label, mapping, set_nid, set_param in bad_key_cases:
            cand = deepcopy(f2_drv)
            cand.setdefault('event_runtime', {'chosen_options': [], 'entered_events': [], 'relic_deltas': {}})
            cand['event_runtime']['assigned_nodes'] = dict(mapping)
            if set_nid is not None:
                _node(cand, set_nid)['param'] = set_param
            invalid_mutations.append((label, cand))

        # 5) Invalid value types / non-37-root / non-dict / extra event_runtime field.
        for label, bad_val in (
            ('bool_true', True),
            ('bool_false', False),
            ('str_root', '10010'),
            ('story_60020', 60020),
            ('relay_60030', 60030),
            ('shop_40010', 40010),
            ('rest_50010', 50010),
            ('subevent_10011', 10011),
        ):
            cand = deepcopy(f2_bound_302)
            cand['event_runtime']['assigned_nodes']['2:0:302'] = bad_val
            if type(bad_val) is int:
                _node(cand, 302)['param'] = bad_val
            invalid_mutations.append((f'bad_val_{label}', cand))

        s_extra = deepcopy(f2_bound_302)
        s_extra['event_runtime']['extra_field'] = 1
        invalid_mutations.append(('extra_runtime_field', s_extra))

        s_not_dict = deepcopy(f2_bound_302)
        s_not_dict['event_runtime']['assigned_nodes'] = ['2:0:302']
        invalid_mutations.append(('assigned_list', s_not_dict))

        # 6) Over-limit (> 42 entries) rejected by event_runtime_valid & state validation.
        s_over = deepcopy(f2_bound_302)
        s_over['event_runtime']['assigned_nodes'] = {f'2:0:{300 + i}': 10010 for i in range(43)}
        invalid_mutations.append(('over_42_cap', s_over))

        for label, bad_state in invalid_mutations:
            with self.subTest(label=label):
                before = deepcopy(bad_state)
                self.assertFalse(rt._basic_state_valid(bad_state), label)
                with self.assertRaises(ValueError, msg=label):
                    act.validate_active(bad_state)
                with self.assertRaises(ValueError, msg=label):
                    act.cold_render_metadata({'active': bad_state})
                self.assertEqual(bad_state, before)

        # Direct event_runtime_valid check rejects 43 keys without mutating state.
        self.assertFalse(ev.event_runtime_valid(s_over))
        # _story_maps_valid rejects forged Floor 2 post-relay cross-floor battle pending without binding.
        s_forged_pending = deepcopy(f2_bound_302)
        s_forged_pending['event_runtime']['assigned_nodes'] = {}
        s_forged_pending['node_id'] = 302
        _node(s_forged_pending, 302)['state'] = 1
        _node(s_forged_pending, 302)['param'] = 4101101
        s_forged_pending['pending'] = {
            'run_id': s_forged_pending['run_id'],
            'floor': 2,
            'hidden': False,
            'map_id': s_forged_pending['map_id'],
            'node_id': 302,
            'kind': 'battle',
            'revision': s_forged_pending['next_pending_revision'],
            'payload': {
                'event_id': 30011,
                'opt_id': 300111,
                'stage': 4101101,
                'force_relic': False,
                'resume_event_id': 0,
                'original_node_param': 10010,
            },
            'queue': [],
        }
        s_forged_pending['next_pending_revision'] += 1
        self.assertFalse(rt._basic_state_valid(s_forged_pending))
        with self.assertRaises(ValueError):
            act.validate_active(s_forged_pending)

        # Unbound cross-floor 10010 inside relay (other_nodes) and post-relay main map must fail cleanly.
        s_post = deepcopy(f2_bound_302)
        s_post['event_runtime']['assigned_nodes'] = {}
        _node(s_post, 302)['state'] = 3
        _node(s_post, 403)['state'] = 3
        _node(s_post, 502)['param'] = 10010
        s_post['other_nodes'] = [
            {'node_id': 9001, 'col': 1, 'row': 3, 'node_type': 8, 'state': 3, 'param': 60030, 'next_id_list': []},
        ]
        self.assertFalse(rt._story_maps_valid(s_post))
        self.assertFalse(rt._basic_state_valid(s_post))

        s_relay_bad = deepcopy(f2_bound_302)
        s_relay_bad['event_runtime']['assigned_nodes'] = {}
        relay_other = deepcopy(s_relay_bad['nodes'])
        next(n for n in relay_other if n['node_id'] == 302)['param'] = 10010
        next(n for n in relay_other if n['node_id'] == 403)['state'] = 3
        s_relay_bad['hidden'] = True
        s_relay_bad['nodes'] = [
            {'node_id': 9001, 'col': 1, 'row': 3, 'node_type': 8, 'state': 0, 'param': 60030, 'next_id_list': []},
        ]
        s_relay_bad['other_nodes'] = relay_other
        self.assertFalse(rt._story_maps_valid(s_relay_bad))
        self.assertFalse(rt._basic_state_valid(s_relay_bad))

        # Pending map_switch or non-active phase blocks both prepare and assign without mutating state.
        s_switch = deepcopy(f2_bound_302)
        _node(s_switch, 403)['state'] = 3
        s_switch['map_switch'] = {'map_id': s_switch['map_id'], 'sign': 2, 'source_node_id': 403}
        s_switch_snap = deepcopy(s_switch)
        with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
            preparation.prepare_choice_event_assignment(s_switch, 502, random_rules.Tape())
        with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
            rt.assign_choice_event(s_switch, 502, 10020)
        self.assertEqual(s_switch, s_switch_snap)

        s_phase = deepcopy(f2_bound_302)
        s_phase['phase'] = 'ending_plot'
        with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
            preparation.prepare_choice_event_assignment(s_phase, 302, random_rules.Tape())
        with self.assertRaisesRegex(ValueError, 'rogue-event-assignment-invalid'):
            rt.assign_choice_event(s_phase, 302, 10010)


if __name__ == '__main__':
    unittest.main()
