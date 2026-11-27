"""Repro and target-contract tests for Floor 2 post-relay event battles and 1310046/1310056 stage overrides.

Note: BattleReport inputs used here are synthetic automation fixtures for server
reducer and validation checks, not live client or battle-server captures.
"""

from copy import deepcopy
import hashlib
from pathlib import Path
import random
import unittest

from v5_server.business import (
    h09_rogueteam as rt,
    h09_rogueteam_events as ev,
    h09_rogueteam_pool301 as p301,
    h09_rogueteam_rules as rules,
)
from v5_server.network.codec import Codec
from tests.network import (
    test_h09_rogueteam_configured_rewards as cfg_rew_t,
    test_h09_rogueteam_configured_run as cfg_t,
    test_h09_rogueteam_natural_run as nat_t,
    test_h09_rogueteam_pool301 as p301_t,
    test_h09_rogueteam_story_routes as story_t,
)


def _node(state, node_id):
    return next(n for n in state['nodes'] if n['node_id'] == node_id)


def _cold(state):
    return nat_t._json_cold_roundtrip(state)


class _ConfiguredStoryOverrideDriver:
    """Zero-internal-RNG driver running configured routes into Floor 2 post-relay."""

    def __init__(self, codec, *, seed=20261114, floor1_overrides=None):
        self.codec = codec
        self.rng = random.Random(seed)
        self.seq = 1
        self.bid = 40000
        self.collection_set = frozenset()
        hero_rows = [
            {'hero_id': 1001, 'temp_id': 0, 'hp_ratio': 10000},
            {'hero_id': 1002, 'temp_id': 0, 'hp_ratio': 10000},
        ]
        meta = cfg_t._metadata(())
        floor1 = rt.floor_intent(1, nat_t._build_floor_choices(1, overrides=floor1_overrides or {}))
        self.metadata = rt.start_configured_run(
            meta,
            nat_t._SAVE_ID,
            hero_rows,
            nat_t._OWNED_HEROES,
            floor1,
            started_at=1700003000,
            difficulty=1,
            maximum_difficulty=2,
            force_configured=True,
        )
        self.preflight(rt.initialization_notifications(self.metadata))

    @property
    def state(self):
        return self.metadata['active']

    @state.setter
    def state(self, value):
        self.metadata['active'] = value

    def preflight(self, packets):
        checked = rt.preflight_frames(self.codec, packets, self.seq)
        self.seq += len(checked)
        return checked

    def _sample(self, domain):
        cands = list(domain['candidates'])
        cnt = min(int(domain['count']), len(cands))
        return cands[:cnt] if len(cands) <= cnt else sorted(self.rng.sample(cands, cnt))

    def finish_battle_win(self, node_id, *, branch, quality=None, preferred_relic=None, step_gain=15):
        node = _node(self.state, node_id)
        drop_intent = {'branch': branch} if branch == 'relic' else {'branch': branch, 'quality': quality}
        with cfg_rew_t._forbid_rng():
            dom = rt.configured_primary_drop_domain(self.state, branch=branch, quality=quality)
        choices = self._sample(dom)
        if preferred_relic is not None and branch == 'relic' and preferred_relic in dom['candidates']:
            if preferred_relic not in choices:
                choices = ([preferred_relic] + [c for c in choices if c != preferred_relic])[:len(choices)]
        deferred_head = None
        if not choices and node['node_type'] == 3:
            cands = rt.configured_relic_candidates(self.state['other_items'])
            deferred_head = cands[:min(3, len(cands))]
        with cfg_rew_t._forbid_rng():
            rewarded = rt.prepare_configured_battle_reward(
                self.state, drop_intent, choices, step_gain, self.collection_set,
                deferred_head_choices=deferred_head,
            )
            packets = rt.configured_battle_reward_notifications(self.state, rewarded)
        self.preflight(packets)
        self.state = rewarded
        self._drain(preferred_pick=preferred_relic)

    def fight_configured_node(
        self,
        node_id,
        *,
        branch=None,
        quality=None,
        preferred_relic=None,
        piggy_trigger=None,
        lose_once=False,
        step_gain=15,
    ):
        node = _node(self.state, node_id)
        if branch is None:
            branch, quality = cfg_rew_t._sample_branch(self.rng, node['node_type'])
        with cfg_rew_t._forbid_rng():
            cur = rt.select_battle_node(self.state, node_id, piggy_trigger=piggy_trigger)
        self.state = cur
        if lose_once:
            self.bid += 1
            bat_loss, id_loss = rt.prepare_battle(
                self.state, battle_type=78, destination=node_id,
                battle_times=1, bid=self.bid, attempt=self.state['next_attempt'],
            )
            after_loss, _ev_l, frames_l = rt.apply_battle_result(bat_loss, id_loss, 2, None)
            self.preflight(frames_l)
            self.state = after_loss
        self.bid += 1
        bat, identity = rt.prepare_battle(
            self.state, battle_type=78, destination=node_id,
            battle_times=1, bid=self.bid, attempt=self.state['next_attempt'],
        )
        won, _ev_w, frames_w = rt.apply_battle_result(bat, identity, 1, None)
        self.preflight(frames_w)
        self.state = won
        self.finish_battle_win(node_id, branch=branch, quality=quality,
                               preferred_relic=preferred_relic, step_gain=step_gain)

    def _drain(self, *, preferred_pick=None):
        while self.state.get('pending') is not None:
            pend = self.state['pending']
            kind = pend['kind']
            if kind == 'reward':
                cands = list(pend['payload']['candidates'])
                pick = preferred_pick if preferred_pick in cands else cands[0]
                r_intent = (
                    p301_t._relic_intent_for(self.state, pick, self.rng)
                    if pend['payload']['reward_type'] == 'relic' and pick in p301.POOL301_ID_SET
                    else None
                )
                follow = rt.configured_followup_reward_domain(
                    self.state, pend['revision'], pick, self.collection_set, relic_intent=r_intent,
                )
                f_choices = self._sample(follow) if follow['required'] else None
                hits_thr = (
                    not follow['required']
                    and not pend['queue']
                    and self.state['attrs'][1] + rt._effective_step_gain(self.state, pend['payload']['step_gain']) >= self.state['attrs'][20]
                )
                mech = sorted(rt._MECHANISM_IDS.difference(self.state['other_items']))[:3] if hits_thr else None
                nxt, _eff, frames = rt.claim_configured_reward(
                    self.state, pend['revision'], pick, self.collection_set,
                    relic_intent=r_intent, followup_choices=f_choices, mechanism_choices=mech,
                )
                self.preflight(frames)
                self.state = nxt
            elif kind == 'mechanism':
                pick_m = pend['payload']['candidates'][0]
                nxt, _eff, frames = rt.claim_threshold_mechanism(
                    self.state, pend['revision'], pick_m, self.collection_set,
                )
                self.preflight(frames)
                self.state = nxt
            else:
                raise AssertionError(f'unexpected pending kind={kind}')

    def resolve_choice(self, node_id, option_id, *, finish_gain=15):
        opened, _eff, frames = rt.open_choice_event(
            self.state, node_id, cross_run_context=nat_t._zero_cross_run_context(),
        )
        self.preflight(frames)
        self.state = opened
        while self.state.get('pending') is not None:
            pend = self.state['pending']
            if pend['kind'] == 'mechanism':
                nxt, _eff, frames = rt.claim_threshold_mechanism(
                    self.state, pend['revision'], pend['payload']['candidates'][0], self.collection_set,
                )
                self.preflight(frames)
                self.state = nxt
                continue
            opts = pend['payload']['options']
            opt = option_id if option_id in opts else (opts[0] if opts else 0)
            closes = (opt == 0 or ev.effective_jump_event_id(opt) == 0) and not pend['queue']
            fg = finish_gain if closes else None
            hits_thr = closes and self.state['attrs'][1] + rt._effective_step_gain(self.state, fg) >= self.state['attrs'][20]
            mech = sorted(rt._MECHANISM_IDS.difference(self.state['other_items']))[:3] if hits_thr else None
            intent = ev.build_event_intent(self.state, opt, rng=self.rng) if opt else None
            nxt, _eff, frames = rt.choose_choice_event(
                self.state, pend['revision'], opt,
                event_intent=intent, cross_run_context=nat_t._zero_cross_run_context(),
                finish_gain=fg, mechanism_choices=mech, collection=self.collection_set,
            )
            self.preflight(frames)
            self.state = nxt

    def visit_shop(self, node_id, *, finish_gain=15):
        before = self.state
        treasure_slots, relic_slots = rt._shop_slot_counts(before)
        owned = {item['id'] for item in before['treasures']} | set(before['other_items'])
        choices = (
            [item for item in rules.SHOP['treasures'] if item not in owned][:treasure_slots]
            + [item for item in rules.SHOP['relics'] if item not in owned][:relic_slots]
        )
        discounts = [60] * len(choices) if '1200001' in before['mechanisms'] else None
        opened = rt.open_basic_shop(
            before, node_id, choices, finish_gain, self.collection_set, discounts=discounts,
        )
        self.preflight(rt.shop_open_notifications(opened, before=before))
        self.state = opened
        before_leave = self.state
        hits_thr = (
            before_leave['attrs'][1] + rt._effective_step_gain(before_leave, finish_gain)
            >= before_leave['attrs'][20]
        )
        mech = sorted(rt._MECHANISM_IDS.difference(before_leave['other_items']))[:3] if hits_thr else None
        left = rt.leave_basic_shop(
            before_leave, before_leave['pending']['revision'], 0,
            mechanism_choices=mech, collection=self.collection_set,
        )
        self.preflight(rt.shop_leave_notifications(left, before=before_leave))
        self.state = left
        self._drain()

    def resolve_story_sequence(self, node_id, options, *, finish_gain=15):
        opened, _eff, frames = rt.open_story_event(
            self.state, node_id, cross_run_context=nat_t._zero_cross_run_context(),
        )
        self.preflight(frames)
        self.state = opened
        for idx, opt in enumerate(options):
            pend = self.state['pending']
            closes = (idx == len(options) - 1) and not pend['queue']
            fg = finish_gain if closes else None
            hits_thr = closes and self.state['attrs'][1] + rt._effective_step_gain(self.state, fg) >= self.state['attrs'][20]
            mech = sorted(rt._MECHANISM_IDS.difference(self.state['other_items']))[:3] if hits_thr else None
            nxt, _eff, frames = rt.choose_story_event(
                self.state, pend['revision'], opt,
                cross_run_context=nat_t._zero_cross_run_context(),
                finish_gain=fg, mechanism_choices=mech, collection=self.collection_set,
            )
            self.preflight(frames)
            self.state = nxt
        if self.state.get('pending') is not None:
            self._drain()

    def advance_to_floor2_post_relay(self, floor2_overrides, *, floor2_elite_relic=None):
        self.fight_configured_node(102, branch='program', quality=1)
        self.fight_configured_node(203, branch='program', quality=2)
        self.resolve_choice(302, 100101)
        self.resolve_choice(401, 100101)
        self.resolve_choice(502, 100101)
        self.visit_shop(603)
        self.fight_configured_node(703, branch='program', quality=3)
        assert self.state['floor_state'] == 1

        floor2 = rt.floor_intent(2, nat_t._build_floor_choices(2, overrides=floor2_overrides))
        self.state = rt.advance_floor(self.state, floor2)
        self.preflight(rt.next_floor_notifications(self.state))

        self.fight_configured_node(102, branch='program', quality=1)
        self.fight_configured_node(
            203,
            branch='relic' if floor2_elite_relic is not None else 'program',
            quality=None if floor2_elite_relic is not None else 2,
            preferred_relic=floor2_elite_relic,
        )
        self.resolve_choice(302, 100802)
        self.resolve_story_sequence(403, [600202, 600221])
        switched, _eff, frames = rt.switch_story_map(self.state, 2)
        self.preflight(frames)
        self.state = switched
        relay_id = self.state['nodes'][0]['node_id']
        self.resolve_story_sequence(relay_id, [600301, 600401, 600411, 600421])
        returned, _eff, frames = rt.switch_story_map(self.state, 3)
        self.preflight(frames)
        self.state = returned


class RogueStageOverridesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = Path(nat_t._SCHEMA_PATH).read_bytes()
        cls.codec = Codec(raw, hashlib.sha256(raw).hexdigest())

    def _story_post_relay_driver(self, floor2_overrides):
        drv = story_t.StoryRunDriver(self.codec, seed=20261114)
        floor1 = {
            302: {'node_type': 7, 'param': 10010},
            401: {'node_type': 7, 'param': 10010},
            502: {'node_type': 7, 'param': 10010},
        }
        drv.start(floor1)
        drv.enter_and_win_battle(102, step_gain=15)
        drv.enter_and_win_battle(203, step_gain=15)
        drv.resolve_choice_event(302, [100101], finish_gain=15)
        drv.resolve_choice_event(401, [100101], finish_gain=15)
        drv.resolve_choice_event(502, [100101], finish_gain=15)
        drv.visit_shop(603, step_gain=15, buy_indices=())
        drv.enter_and_win_battle(703, step_gain=15)

        drv.advance_to_next_floor(2, floor2_overrides)
        drv.enter_and_win_battle(102, step_gain=15, mechanism_choices=drv.available_mechanism_choices())
        drv.enter_and_win_battle(203, step_gain=15, mechanism_choices=drv.available_mechanism_choices())
        drv.resolve_choice_room(302, 100802, finish_gain=15, claim_mechanism_id=1200001)
        drv.resolve_story_event(403, [600202, 600221])
        relay_id = drv.state['nodes'][0]['node_id']
        drv.resolve_story_event(relay_id, [600301, 600401, 600411, 600421])
        self.assertFalse(drv.state['hidden'])
        self.assertEqual(len(drv.state['other_nodes']), 1)
        self.assertEqual(drv.state['other_nodes'][0]['state'], 3)
        return drv

    def _finish_floor2_and_advance(self, drv):
        drv.visit_shop(603, finish_gain=15) if isinstance(drv, _ConfiguredStoryOverrideDriver) else drv.visit_shop(
            603, step_gain=15, buy_indices=(), mechanism_choices=drv.available_mechanism_choices(),
        )
        if isinstance(drv, _ConfiguredStoryOverrideDriver):
            drv.fight_configured_node(703, branch='program', quality=3)
        else:
            drv.enter_and_win_battle(703, step_gain=15, mechanism_choices=drv.available_mechanism_choices())
        self.assertEqual(drv.state['floor_state'], 1)
        floor3 = rt.floor_intent(3, nat_t._build_floor_choices(3, overrides={}))
        next_s = rt.advance_floor(drv.state, floor3)
        self.assertEqual(next_s['floor'], 3)

    def test_floor2_post_relay_event_battle_renders_retries_and_restores(self):
        """Post-relay Floor 2 choice event battle (30070 -> 300701) must open, cold-render, retry, and restore."""
        floor2 = {
            302: {'node_type': 7, 'param': 10080},
            502: {'node_type': 7, 'param': 30070},
        }
        drv = self._story_post_relay_driver(floor2)
        opened, _eff, frames = rt.open_choice_event(
            drv.state, 502, cross_run_context=nat_t._zero_cross_run_context(),
        )
        drv.preflight(frames)

        # Target behavior: choosing battle option 300701 sets node param to 4101101 with pending kind='battle'
        # and passes initialization_notifications + _basic_state_valid on the returned Floor 2 map.
        battle_state, _eff, frames = rt.choose_choice_event(
            opened,
            opened['pending']['revision'],
            300701,
            cross_run_context=nat_t._zero_cross_run_context(),
        )
        drv.preflight(frames)
        self.assertEqual(battle_state['pending']['kind'], 'battle')
        self.assertEqual(battle_state['pending']['payload']['original_node_param'], 30070)
        self.assertEqual(_node(battle_state, 502)['param'], 4101101)
        before_ev = deepcopy(battle_state)
        self.assertTrue(rt._basic_state_valid(_cold(battle_state)))
        drv.preflight(rt.initialization_notifications({'active': _cold(battle_state)}))
        self.assertEqual(battle_state, before_ev)

        # Loss retains pending battle and effective stage 4101101 so retry works.
        prep_loss, id_loss = rt.prepare_battle(
            battle_state, battle_type=78, destination=502, battle_times=1,
            bid=50001, attempt=battle_state['next_attempt'],
        )
        after_loss, _ev_l, frames_l = rt.apply_battle_result(prep_loss, id_loss, 2, None)
        drv.preflight(frames_l)
        self.assertEqual(_node(after_loss, 502)['param'], 4101101)
        self.assertTrue(rt._basic_state_valid(_cold(after_loss)))

        # Retry & win restores original_node_param=30070 cleanly and advances to Floor 3.
        prep_win, id_win = rt.prepare_battle(
            after_loss, battle_type=78, destination=502, battle_times=1,
            bid=50002, attempt=after_loss['next_attempt'],
        )
        won, _ev_w, frames_w = rt.apply_battle_result(prep_win, id_win, 1, None)
        drv.preflight(frames_w)
        owned_prog = {t['id'] for t in won['treasures']}
        picks = [pid for pid in rt.ALL_PROGRAM_IDS if pid not in owned_prog][:won['attrs'].get(10, 3)]
        rewarded, _eff_r, frames_r = rt.resolve_event_battle(
            won, choices=picks, finish_gain=15, collection=drv.collection_set,
            cross_run_context=nat_t._zero_cross_run_context(),
        )
        drv.preflight(frames_r)
        self.assertEqual(_node(rewarded, 502)['param'], 30070)
        self.assertTrue(rt._basic_state_valid(_cold(rewarded)))
        drv.preflight(rt.initialization_notifications({'active': _cold(rewarded)}))
        hits_thr = (
            rewarded['attrs'][1] + rt._effective_step_gain(rewarded, 15)
            >= rewarded['attrs'][20]
        )
        claimed, _eff_c, frames_c = rt.claim_battle_treasure(
            rewarded, rewarded['pending']['revision'], picks[0], drv.collection_set,
            mechanism_choices=drv.available_mechanism_choices() if hits_thr else None,
        )
        drv.preflight(frames_c)
        if claimed.get('pending') and claimed['pending']['kind'] == 'mechanism':
            pick_m = claimed['pending']['payload']['candidates'][0]
            claimed, _eff_m, frames_m = rt.claim_threshold_mechanism(
                claimed, claimed['pending']['revision'], pick_m, drv.collection_set,
            )
            drv.preflight(frames_m)
        self.assertEqual(_node(claimed, 502)['state'], 3)
        self.assertEqual(_node(claimed, 502)['param'], 30070)
        drv.state = claimed
        self._finish_floor2_and_advance(drv)

    def test_floor2_post_relay_configured_silence_1310046_renders_retries_and_restores(self):
        """Post-relay Floor 2 Elite silence (1310046) must render/retry at 4101101 and restore original_stage on win."""
        elite_stage = 4102202
        floor2 = {
            302: {'node_type': 7, 'param': 10080},
            504: {'node_type': 2, 'param': elite_stage},
        }
        drv = _ConfiguredStoryOverrideDriver(self.codec, seed=20261114)
        drv.advance_to_floor2_post_relay(floor2, floor2_elite_relic=1310046)
        self.assertIn(1310046, drv.state['other_items'])
        self.assertEqual(drv.state['effect_runtime']['silence_remaining'], 2)

        silenced = rt.select_battle_node(drv.state, 504)
        self.assertEqual(_node(silenced, 504)['param'], 4101101)
        self.assertEqual(silenced['effect_runtime']['silenced_nodes'], {
            '504': {
                'original_node_type': 2,
                'original_stage': elite_stage,
                'effective_stage': 4101101,
            },
        })
        before_sil = deepcopy(silenced)
        self.assertTrue(rt._basic_state_valid(_cold(silenced)))
        drv.preflight(rt.initialization_notifications({'active': _cold(silenced)}))
        self.assertEqual(silenced, before_sil)

        # Loss preserves effective stage 4101101 and override record without consuming 1310046.
        prep_loss, id_loss = rt.prepare_battle(
            silenced, battle_type=78, destination=504, battle_times=1,
            bid=60001, attempt=silenced['next_attempt'],
        )
        after_loss, _ev_l, frames_l = rt.apply_battle_result(prep_loss, id_loss, 2, None)
        drv.preflight(frames_l)
        self.assertEqual(_node(after_loss, 504)['param'], 4101101)
        self.assertIn('504', after_loss['effect_runtime']['silenced_nodes'])
        self.assertEqual(after_loss['effect_runtime']['silence_remaining'], 2)
        self.assertEqual(after_loss['effect_runtime']['counters'].get('13100461', {'moment_time': 0})['moment_time'], 0)

        # Retry & win consumes victory, restores original_stage before popping override record.
        prep_win, id_win = rt.prepare_battle(
            after_loss, battle_type=78, destination=504, battle_times=1,
            bid=60002, attempt=after_loss['next_attempt'],
        )
        won, _ev_w, frames_w = rt.apply_battle_result(prep_win, id_win, 1, None)
        drv.preflight(frames_w)
        drv.state = won
        drv.finish_battle_win(504, branch='program', quality=2)
        self.assertEqual(_node(drv.state, 504)['state'], 3)
        self.assertEqual(_node(drv.state, 504)['param'], elite_stage)
        self.assertEqual(drv.state['effect_runtime']['silenced_nodes'], {})
        self.assertEqual(drv.state['effect_runtime']['silence_remaining'], 1)
        self.assertEqual(drv.state['effect_runtime']['counters']['13100461']['moment_time'], 1)

        # 2nd charge of 1310046 also applies to Boss 703 (node_type=3), renders, retries, restores boss stage, and finishes Floor 2.
        drv.visit_shop(603, finish_gain=15)
        boss_orig = _node(drv.state, 703)['param']
        boss_sil = rt.select_battle_node(drv.state, 703)
        self.assertEqual(_node(boss_sil, 703)['param'], 4101101)
        self.assertEqual(boss_sil['effect_runtime']['silenced_nodes'], {
            '703': {'original_node_type': 3, 'original_stage': boss_orig, 'effective_stage': 4101101},
        })
        self.assertTrue(rt._basic_state_valid(_cold(boss_sil)))
        drv.preflight(rt.initialization_notifications({'active': _cold(boss_sil)}))
        drv.state = boss_sil
        b_prep, b_id = rt.prepare_battle(
            drv.state, battle_type=78, destination=703, battle_times=1,
            bid=60101, attempt=drv.state['next_attempt'],
        )
        b_won, _ev_b, b_frames = rt.apply_battle_result(b_prep, b_id, 1, None)
        drv.preflight(b_frames)
        drv.state = b_won
        drv.finish_battle_win(703, branch='program', quality=3)
        self.assertEqual(_node(drv.state, 703)['state'], 3)
        self.assertEqual(_node(drv.state, 703)['param'], boss_orig)
        self.assertEqual(drv.state['effect_runtime']['silenced_nodes'], {})
        self.assertEqual(drv.state['effect_runtime']['silence_remaining'], 0)
        self.assertFalse(p301.has_active_relic(drv.state, 1310046))
        self.assertEqual(drv.state['floor_state'], 1)
        floor3 = rt.floor_intent(3, nat_t._build_floor_choices(3, overrides={}))
        self.assertEqual(rt.advance_floor(drv.state, floor3)['floor'], 3)

    def test_floor1_silence_1310046_restores_param_on_reward_in_both_configured_and_legacy(self):
        """Consuming a silenced victory on Floor 1 must restore original_stage into node['param'] during reward & completion."""
        floor1_elite = 4101202
        floor1_normal = 4101102
        floor1 = {
            102: {'node_type': 1, 'param': floor1_normal},
            203: {'node_type': 2, 'param': floor1_elite},
        }
        drv = _ConfiguredStoryOverrideDriver(self.codec, seed=77, floor1_overrides=floor1)
        drv.fight_configured_node(102, branch='program', quality=1)
        # Grant 1310046 via core relic acquisition helper before entering Elite 203.
        s = deepcopy(drv.state)
        ev.apply_any_relic_acquisition(s, 1310046)
        silenced = rt.select_battle_node(s, 203)
        self.assertEqual(_node(silenced, 203)['param'], 4101101)

        # Configured reward path restores original_stage immediately when consuming battle_victory.
        bat, ident = rt.prepare_battle(
            silenced, battle_type=78, destination=203, battle_times=1,
            bid=70001, attempt=silenced['next_attempt'],
        )
        won, _ev_w, _frames = rt.apply_battle_result(bat, ident, 1, None)
        dom = rt.configured_primary_drop_domain(won, branch='program', quality=2)
        rewarded = rt.prepare_configured_battle_reward(
            won, {'branch': 'program', 'quality': 2},
            dom['candidates'][:dom['count']], 15, frozenset(),
        )
        self.assertEqual(_node(rewarded, 203)['param'], floor1_elite)
        self.assertEqual(rewarded['effect_runtime']['silenced_nodes'], {})
        self.assertTrue(rt._basic_state_valid(_cold(rewarded)))
        drv.preflight(rt.initialization_notifications({'active': _cold(rewarded)}))
        rt.validate_floor_intent({
            'policy': rt.POLICY_VERSION,
            'floor': 1,
            'nodes': [
                dict(n, state=0 if n['col'] == 1 else 2)
                for n in rewarded['nodes']
            ],
        })

        # Unconfigured legacy run (no run_config) via prepare_battle_treasure_reward must also restore & cold-render.
        legacy_meta = cfg_t._metadata(())
        legacy_f1 = rt.floor_intent(1, nat_t._build_floor_choices(1, overrides=floor1))
        legacy_run = rt.start_default_run(
            legacy_meta, nat_t._SAVE_ID,
            [{'hero_id': 1001, 'temp_id': 0}, {'hero_id': 1002, 'temp_id': 0}],
            nat_t._OWNED_HEROES, legacy_f1, started_at=1700003100,
        )
        ls = legacy_run['active']
        ls = rt.select_battle_node(ls, 102)
        lb, lid = rt.prepare_battle(ls, battle_type=78, destination=102, battle_times=1, bid=70010, attempt=ls['next_attempt'])
        lw, _ev_lw, _ = rt.apply_battle_result(lb, lid, 1, None)
        ls = rt.prepare_battle_treasure_reward(
            lw, [pid for pid in rt.ALL_PROGRAM_IDS if rules.ITEMS[str(pid)]['sub_type'] == 1][:3], 15, frozenset(),
        )
        ls, _, _ = rt.claim_battle_treasure(ls, ls['pending']['revision'], ls['pending']['payload']['candidates'][0], frozenset())
        p301.apply_relic_acquisition(ls, 1310046, frozenset())
        ls_sil = rt.select_battle_node(ls, 203)
        self.assertEqual(_node(ls_sil, 203)['param'], 4101101)
        ls_b, ls_id = rt.prepare_battle(ls_sil, battle_type=78, destination=203, battle_times=1, bid=70011, attempt=ls_sil['next_attempt'])
        ls_w, _ev_lsw, _ = rt.apply_battle_result(ls_b, ls_id, 1, None)
        legacy_choices = [pid for pid in rt.ALL_PROGRAM_IDS if rules.ITEMS[str(pid)]['sub_type'] >= 2 and pid not in {t['id'] for t in ls_w['treasures']}][:3]
        legacy_rewarded = rt.prepare_battle_treasure_reward(ls_w, legacy_choices, 15, frozenset())
        self.assertEqual(_node(legacy_rewarded, 203)['param'], floor1_elite)
        self.assertEqual(legacy_rewarded['effect_runtime']['silenced_nodes'], {})
        self.assertTrue(rt._basic_state_valid(_cold(legacy_rewarded)))
        rt.preflight_frames(self.codec, rt.initialization_notifications({'active': _cold(legacy_rewarded)}), 1)

    def test_floor2_post_relay_piggy_1310056_records_retries_and_restores_original_stage(self):
        """1310056 piggy override on type-1 room records original_stage in silenced_nodes, survives loss, and restores on win."""
        norm_stage = 4102103
        elite_stage = 4102203
        floor2 = {
            302: {'node_type': 7, 'param': 10080},
            504: {'node_type': 1, 'param': norm_stage},
        }
        drv = _ConfiguredStoryOverrideDriver(self.codec, seed=20261115)
        drv.advance_to_floor2_post_relay(floor2, floor2_elite_relic=1310056)
        self.assertIn(1310056, drv.state['other_items'])

        piggy = rt.select_battle_node(drv.state, 504, piggy_trigger=True)
        self.assertEqual(_node(piggy, 504)['param'], 4105101)
        self.assertIn(1310056, piggy['effect_runtime']['expired_items'])
        self.assertEqual(piggy['effect_runtime']['counters']['13100561'], {'moment_time': 1, 'calc_value': 1})
        self.assertEqual(piggy['effect_runtime']['silenced_nodes'], {
            '504': {
                'original_node_type': 1,
                'original_stage': norm_stage,
                'effective_stage': 4105101,
            },
        })
        before_piggy = deepcopy(piggy)
        self.assertTrue(rt._basic_state_valid(_cold(piggy)))
        drv.preflight(rt.initialization_notifications({'active': _cold(piggy)}))
        self.assertEqual(piggy, before_piggy)

        # Loss retains piggy override & 4105101 so retry still enters 4105101.
        prep_loss, id_loss = rt.prepare_battle(
            piggy, battle_type=78, destination=504, battle_times=1,
            bid=80001, attempt=piggy['next_attempt'],
        )
        after_loss, _ev_l, frames_l = rt.apply_battle_result(prep_loss, id_loss, 2, None)
        drv.preflight(frames_l)
        self.assertEqual(_node(after_loss, 504)['param'], 4105101)
        self.assertIn('504', after_loss['effect_runtime']['silenced_nodes'])

        # Retry & win consumes victory, restores original_stage=4102103, pops record, and advances cleanly.
        prep_win, id_win = rt.prepare_battle(
            after_loss, battle_type=78, destination=504, battle_times=1,
            bid=80002, attempt=after_loss['next_attempt'],
        )
        won, _ev_w, frames_w = rt.apply_battle_result(prep_win, id_win, 1, None)
        drv.preflight(frames_w)
        drv.state = won
        drv.finish_battle_win(504, branch='program', quality=1)
        self.assertEqual(_node(drv.state, 504)['state'], 3)
        self.assertEqual(_node(drv.state, 504)['param'], norm_stage)
        self.assertEqual(drv.state['effect_runtime']['silenced_nodes'], {})
        self._finish_floor2_and_advance(drv)

        # Piggy must never apply to non-type-1 rooms (Elite node_type=2).
        drv2 = _ConfiguredStoryOverrideDriver(self.codec, seed=20261116)
        drv2.advance_to_floor2_post_relay({302: {'node_type': 7, 'param': 10080}, 504: {'node_type': 2, 'param': elite_stage}},
                                         floor2_elite_relic=1310056)
        before_bad = deepcopy(drv2.state)
        with self.assertRaisesRegex(ValueError, 'rogue-piggy-intent-invalid'):
            rt.select_battle_node(drv2.state, 504, piggy_trigger=True)
        self.assertEqual(drv2.state, before_bad)

    def test_silenced_nodes_and_event_battle_tampering_rejected_without_mutation(self):
        """Forged silenced_nodes / piggy / event-battle override records must never validate as wildcard stages."""
        floor2 = {
            302: {'node_type': 7, 'param': 10080},
            502: {'node_type': 7, 'param': 30070},
            504: {'node_type': 2, 'param': 4102202},
        }
        drv = _ConfiguredStoryOverrideDriver(self.codec, seed=20261117)
        drv.advance_to_floor2_post_relay(floor2)
        base = drv.state

        mutations = []

        # 1. Cross-node borrowing: record belongs to 502 while active/unentered node_id is 504 or 0.
        s_cross = deepcopy(base)
        _node(s_cross, 502)['param'] = 4101101
        p301.ensure_runtime(s_cross)['silenced_nodes']['502'] = {
            'original_node_type': 7, 'original_stage': 30070, 'effective_stage': 4101101,
        }
        mutations.append(('cross_node', s_cross))

        # 2. Wrong-floor original_stage (Floor 1 stage on Floor 2 Elite 504).
        s_floor = deepcopy(base)
        s_floor['node_id'] = 504
        _node(s_floor, 504)['param'] = 4101101
        p301.ensure_runtime(s_floor)['silenced_nodes']['504'] = {
            'original_node_type': 2, 'original_stage': 4101201, 'effective_stage': 4101101,
        }
        mutations.append(('cross_floor_stage', s_floor))

        # 3. Piggy effective_stage 4105101 on non-type-1 node (Elite 504).
        s_piggy_type2 = deepcopy(base)
        s_piggy_type2['node_id'] = 504
        _node(s_piggy_type2, 504)['param'] = 4105101
        p301.ensure_runtime(s_piggy_type2)['silenced_nodes']['504'] = {
            'original_node_type': 2, 'original_stage': 4102202, 'effective_stage': 4105101,
        }
        mutations.append(('piggy_on_elite_type2', s_piggy_type2))

        s_piggy_fake_type1 = deepcopy(s_piggy_type2)
        s_piggy_fake_type1['effect_runtime']['silenced_nodes']['504']['original_node_type'] = 1
        mutations.append(('piggy_mismatch_node_type', s_piggy_fake_type1))

        # 4. Illegal effective_stage (4103301 instead of 4101101 / 4105101).
        s_eff = deepcopy(base)
        s_eff['node_id'] = 504
        _node(s_eff, 504)['param'] = 4103301
        p301.ensure_runtime(s_eff)['silenced_nodes']['504'] = {
            'original_node_type': 2, 'original_stage': 4102202, 'effective_stage': 4103301,
        }
        mutations.append(('bad_effective_stage', s_eff))

        # 5. Stale override on already completed node (state == 3).
        s_done = deepcopy(base)
        _node(s_done, 504)['state'] = 3
        _node(s_done, 504)['param'] = 4101101
        p301.ensure_runtime(s_done)['silenced_nodes']['504'] = {
            'original_node_type': 2, 'original_stage': 4102202, 'effective_stage': 4101101,
        }
        mutations.append(('completed_node_with_override', s_done))

        # 6. Mismatched live node['param'] vs override effective_stage.
        s_mismatch = deepcopy(base)
        s_mismatch['node_id'] = 504
        p301.ensure_runtime(s_mismatch)['silenced_nodes']['504'] = {
            'original_node_type': 2, 'original_stage': 4102202, 'effective_stage': 4101101,
        }
        mutations.append(('param_effective_mismatch', s_mismatch))

        # 7. Forged pending['kind'] == 'battle' original_node_param (Floor 1 event 10010 on Floor 2).
        s_ev_bad = deepcopy(base)
        s_ev_bad['node_id'] = 502
        _node(s_ev_bad, 502)['state'] = 1
        _node(s_ev_bad, 502)['param'] = 4101101
        s_ev_bad['pending'] = {
            'run_id': s_ev_bad['run_id'],
            'floor': 2,
            'hidden': False,
            'map_id': s_ev_bad['map_id'],
            'node_id': 502,
            'kind': 'battle',
            'revision': 1,
            'payload': {
                'event_id': 30070,
                'opt_id': 300701,
                'stage': 4101101,
                'original_node_param': 10010,
                'resume_event_id': 0,
                'reward_mode': 'program',
                'step_gain': None,
            },
            'queue': [],
        }
        s_ev_bad['next_pending_revision'] = max(2, s_ev_bad['next_pending_revision'])
        mutations.append(('forged_event_original_param', s_ev_bad))

        # 8. Valid-looking 4101101 silence record WITHOUT active 1310046 relic lease.
        s_no_silence_relic = deepcopy(base)
        s_no_silence_relic['node_id'] = 504
        _node(s_no_silence_relic, 504)['param'] = 4101101
        p301.ensure_runtime(s_no_silence_relic)['silenced_nodes']['504'] = {
            'original_node_type': 2, 'original_stage': 4102202, 'effective_stage': 4101101,
        }
        mutations.append(('silence_without_relic', s_no_silence_relic))

        # 9. Valid-looking 4105101 piggy record on type-1 node WITHOUT spent 1310056 trigger.
        drv_norm = _ConfiguredStoryOverrideDriver(self.codec, seed=20261118)
        drv_norm.advance_to_floor2_post_relay({302: {'node_type': 7, 'param': 10080}, 504: {'node_type': 1, 'param': 4102103}})
        s_no_piggy_relic = deepcopy(drv_norm.state)
        s_no_piggy_relic['node_id'] = 504
        _node(s_no_piggy_relic, 504)['param'] = 4105101
        p301.ensure_runtime(s_no_piggy_relic)['silenced_nodes']['504'] = {
            'original_node_type': 1, 'original_stage': 4102103, 'effective_stage': 4105101,
        }
        mutations.append(('piggy_without_relic', s_no_piggy_relic))

        # 10. Silenced record points at 504 while state.node_id points at 603 (cross-node active selection).
        s_nid_mismatch = deepcopy(base)
        ev.apply_any_relic_acquisition(s_nid_mismatch, 1310046)
        s_nid_mismatch['node_id'] = 603
        _node(s_nid_mismatch, 504)['param'] = 4101101
        p301.ensure_runtime(s_nid_mismatch)['silenced_nodes']['504'] = {
            'original_node_type': 2, 'original_stage': 4102202, 'effective_stage': 4101101,
        }
        mutations.append(('active_node_id_mismatch', s_nid_mismatch))

        for label, bad in mutations:
            with self.subTest(label=label):
                snap = deepcopy(bad)
                self.assertFalse(rt._basic_state_valid(bad))
                with self.assertRaises(ValueError):
                    rt.initialization_notifications({'active': bad})
                if label != 'cross_node' and label != 'completed_node_with_override':
                    with self.assertRaises(ValueError):
                        rt.prepare_battle(
                            bad, battle_type=78, destination=bad['node_id'],
                            battle_times=1, bid=90001, attempt=bad['next_attempt'],
                        )
                self.assertEqual(bad, snap)

    def test_floor2_post_relay_configured_event_battle_renders_and_restores(self):
        """Configured Floor 2 post-relay choice event battle (30070 -> 300701) cold-renders and restores cleanly."""
        floor2 = {
            302: {'node_type': 7, 'param': 10080},
            502: {'node_type': 7, 'param': 30070},
        }
        drv = _ConfiguredStoryOverrideDriver(self.codec, seed=20261119)
        drv.advance_to_floor2_post_relay(floor2)
        opened, _eff, frames = rt.open_choice_event(
            drv.state, 502, cross_run_context=nat_t._zero_cross_run_context(),
        )
        drv.preflight(frames)
        battle_state, _eff, frames = rt.choose_choice_event(
            opened, opened['pending']['revision'], 300701,
            cross_run_context=nat_t._zero_cross_run_context(),
        )
        drv.preflight(frames)
        before_ev = deepcopy(battle_state)
        self.assertTrue(rt._basic_state_valid(_cold(battle_state)))
        drv.preflight(rt.initialization_notifications({'active': _cold(battle_state)}))
        self.assertEqual(battle_state, before_ev)
        prep, ident = rt.prepare_battle(
            battle_state, battle_type=78, destination=502, battle_times=1,
            bid=91001, attempt=battle_state['next_attempt'],
        )
        won, _ev_w, frames_w = rt.apply_battle_result(prep, ident, 1, None)
        drv.preflight(frames_w)
        dom = rt.configured_event_battle_drop_domain(won)
        resolved, _eff_r, frames_r = rt.resolve_configured_event_battle(
            won, choices=dom['candidates'][:dom['count']], finish_gain=15,
            collection=drv.collection_set, cross_run_context=nat_t._zero_cross_run_context(),
        )
        drv.preflight(frames_r)
        self.assertEqual(_node(resolved, 502)['param'], 30070)
        self.assertTrue(rt._basic_state_valid(_cold(resolved)))
        drv.state = resolved
        drv._drain()
        self.assertEqual(_node(drv.state, 502)['state'], 3)
        self.assertEqual(_node(drv.state, 502)['param'], 30070)
        self._finish_floor2_and_advance(drv)


if __name__ == '__main__':
    unittest.main()
