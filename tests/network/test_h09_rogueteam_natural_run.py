"""Package #3 tests: genuine 1->2->3 floor natural-route driver, cold JSON zero-RNG replay, guards, and typed settlement effects."""
from copy import deepcopy
import hashlib
import json
import os
import random
import unittest
from unittest.mock import patch

from v5_server.business import (
    h09_rogueteam as rt,
    h09_rogueteam_event_data as ed,
    h09_rogueteam_events as ev,
    h09_rogueteam_pool301 as p301,
    h09_rogueteam_rules as rules,
)
from v5_server.network.codec import Codec

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
_SCHEMA_PATH = os.path.join(_REPO_ROOT, 'v5_server', 'artifacts', 'app307-resource321-static', 'schema.json')
_SAVE_ID = '11111111-1111-4111-8111-111111111111'
_OWNED_HEROES = frozenset((1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008))


def _load_codec():
    with open(_SCHEMA_PATH, 'rb') as fp:
        raw = fp.read()
    return Codec(raw, hashlib.sha256(raw).hexdigest())


def _zero_cross_run_context(save_id=_SAVE_ID):
    return {
        'save_id': save_id,
        'difficulty_clears': {},
        'ending_clears': {},
        'unlocked_tech': [],
        'tutorial_completed': False,
    }


def _json_cold_roundtrip(obj):
    raw = json.dumps(obj, ensure_ascii=True, allow_nan=False, separators=(',', ':'))
    loaded = json.loads(raw)

    def _fix_state(s):
        if isinstance(s, dict) and isinstance(s.get('attrs'), dict):
            s['attrs'] = {int(k): v for k, v in s['attrs'].items()}
        if isinstance(s, dict) and isinstance(s.get('active'), dict):
            _fix_state(s['active'])
        return s

    return _fix_state(loaded)


def _forbid_rng(*_args, **_kwargs):
    raise AssertionError('RNG must not be called during cold replay or notification rendering')


def _node(state, node_id):
    return next(n for n in state['nodes'] if n['node_id'] == node_id)


def _build_floor_choices(floor, *, overrides):
    """Build valid 14-node FLOOR_LAYOUT choices from overrides[node_id] using genuine FLOOR_ROOMS params."""
    boss_param = rt.FLOOR_ROOMS['4003' if floor == 3 else f'{3000 + floor}']['params'][0]
    norm_param = rt.FLOOR_ROOMS[f'{1000 + floor}']['params'][0]
    elite_param = rt.FLOOR_ROOMS[f'{2000 + floor}']['params'][0]
    ev_default = rt.FLOOR_ROOMS[f'{7000 + floor}']['params'][0]
    out = []
    for col, rows in enumerate(rt.FLOOR_LAYOUT, 1):
        for row in rows:
            nid = col * 100 + row
            if nid in overrides:
                out.append(dict(overrides[nid]))
            elif col == 1:
                out.append({'node_type': 1, 'param': norm_param})
            elif col == 2:
                out.append({'node_type': 2, 'param': elite_param})
            elif col == 7:
                out.append({'node_type': 4 if floor == 3 else 3, 'param': boss_param})
            elif col == 6:
                if floor == 3:
                    out.append({'node_type': 8, 'param': rt.FLOOR_ROOMS['8001']['params'][0]})
                else:
                    out.append({'node_type': 5, 'param': 0})
            elif floor == 2 and col == 4 and row == 3:
                out.append({'node_type': 8, 'param': rt.FLOOR_ROOMS['8002']['params'][0]})
            else:
                out.append({'node_type': 7, 'param': ev_default})
    return out


class NaturalRunDriver:
    """Caller-side deterministic natural-route test driver (never mutates raw engine state)."""

    def __init__(self, codec, *, seed=20261113, heroes=(1001, 1002)):
        self.codec = codec
        self.rng = random.Random(seed)
        self.seq = 1
        self.bid = 10000
        self.attempt = 1
        self.collection_map = {}  # type_bucket -> sorted unique ints
        self.new_collection = []  # unique ints newly unlocked this run
        self.external_effects = []
        self.metadata = {
            '_next_run': 21,
            'active': None,
            'unlocked_tech': [],
            'single_cast_max': 0,
        }
        self._heroes = [{'hero_id': h, 'temp_id': 0} for h in heroes]

    @property
    def collection_set(self):
        return {iid for vals in self.collection_map.values() for iid in vals}

    @property
    def state(self):
        return self.metadata['active']

    @state.setter
    def state(self, value):
        self.metadata['active'] = value

    def preflight(self, frames):
        checked = rt.preflight_frames(self.codec, frames, self.seq)
        self.seq += len(checked)
        return checked

    def _record_external_effect(self, tag, effect):
        if not effect:
            return
        added = []
        if isinstance(effect.get('collection_add'), int):
            added.append(effect['collection_add'])
        for iid in effect.get('collection_adds', []) or ():
            if iid not in added:
                added.append(iid)
        for iid in added:
            if iid in rt._MECHANISM_IDS:
                bucket = 2
            elif str(iid) in rules.ITEMS:
                bucket = rules.ITEMS[str(iid)]['type']
            else:
                continue
            cur_bucket = self.collection_map.setdefault(bucket, [])
            if iid not in cur_bucket:
                cur_bucket.append(iid)
                self.new_collection.append(iid)
        if added or effect.get('requires_permanent_report_index') or effect.get('requires_outside_frame'):
            self.external_effects.append({'tag': tag, 'effect': deepcopy(effect)})

    def start(self, floor1_overrides, *, started_at=1700001000):
        reserved_meta, reserved_id = rt.reserve_run_id(self.metadata)
        assert reserved_id == self.metadata['_next_run']
        assert reserved_meta['_next_run'] == reserved_id + 1
        f1 = rt.floor_intent(1, _build_floor_choices(1, overrides=floor1_overrides))
        started = rt.start_default_run(
            self.metadata,
            _SAVE_ID,
            self._heroes,
            _OWNED_HEROES,
            f1,
            started_at=started_at,
        )
        assert started['active']['run_id'] == reserved_id
        assert started['_next_run'] == reserved_meta['_next_run']
        self.metadata = started
        self.preflight(rt.initialization_notifications(self.metadata))
        return self.state

    def open_nodes(self):
        return [n['node_id'] for n in self.state['nodes'] if n['state'] == 0]

    def sample_treasure_choices(self, node_type):
        need_sub = 3 if node_type == 3 else (2 if node_type == 2 else 1)
        need_cnt = max(1, self.state['attrs'].get(10, 3))
        owned = {t['id'] for t in self.state['treasures']}
        pool = [
            int(k) for k, v in sorted(rules.CLIENT_AFFIX_ITEMS.items(), key=lambda kv: int(kv[0]))
            if rules.ITEMS[k]['sub_type'] >= need_sub and int(k) not in owned
        ]
        # Prefer exact sub_type first as caller would sample from floor pool
        exact = [iid for iid in pool if rules.ITEMS[str(iid)]['sub_type'] == need_sub]
        cand = exact if len(exact) >= need_cnt else pool
        return list(self.rng.sample(cand, need_cnt))

    def sample_relic_choices(self, *, preferred=None):
        avail = p301.pool301_candidates(self.state['other_items'])
        picks = []
        if preferred is not None and preferred in avail:
            picks.append(preferred)
        rem = [x for x in avail if x not in picks]
        picks.extend(self.rng.sample(rem, min(3 - len(picks), len(rem))))
        return picks

    def sample_shop_choices(self):
        owned_t = {t['id'] for t in self.state['treasures']}
        owned_r = set(self.state['other_items'])
        tr_pool = sorted(
            (rules.SHOP['prices'][str(i)]['price'], i)
            for i in rules.SHOP['treasures']
            if i not in owned_t and rules.SHOP['prices'].get(str(i))
        )
        # Keep cheapest affordable candidates in sample window when poor, full sample when rich
        cheap_tr = [i for _p, i in tr_pool[:8]]
        tr_picks = self.rng.sample(cheap_tr, 2)
        rl_pool = [i for i in rules.SHOP['relics'] if i not in owned_r]
        rl_picks = self.rng.sample(rl_pool, 2)
        return tr_picks + rl_picks

    def sample_relic_intent(self, iid):
        tr_map = {}
        up_map = {}
        owned_tr = {t['id'] for t in self.state['treasures']}
        up_eligible = list(p301.upgradeable_treasure_ids(self.state['treasures']))
        for eff in p301.ITEM_EFFECTS.get(iid, ()):
            eid, moment, action, params = eff['id'], eff['moment'], eff['action'], eff['params']
            if moment == 1 and action == 1016:
                pool_id, low, high, count = params
                eligible = p301.pool_400_candidates(pool_id, low, high, owned_tr)
                want = min(count, len(eligible))
                picks = sorted(self.rng.sample(eligible, want)) if len(eligible) > want else list(eligible)
                tr_map[str(eid)] = picks
                owned_tr.update(picks)
            elif moment == 1 and action == 1012:
                _, count = params
                want = min(count, len(up_eligible))
                picks = list(self.rng.sample(up_eligible, want)) if len(up_eligible) > want else list(up_eligible)
                up_map[str(eid)] = picks
        return {'treasures': tr_map, 'upgrades': up_map} if (tr_map or up_map) else None

    def _pick_mechanism(self, preferred=1200001):
        pend = self.state['pending']
        assert pend is not None and pend['kind'] == 'mechanism'
        pick = preferred if preferred in pend['payload']['candidates'] else pend['payload']['candidates'][0]
        next_s, mech_eff, m_frames = rt.claim_threshold_mechanism(
            self.state, pend['revision'], pick, self.collection_set,
        )
        self.preflight(m_frames)
        self._record_external_effect(f'mech:{pick}', mech_eff)
        self.state = next_s
        return next_s

    def enter_and_win_battle(
        self,
        node_id,
        *,
        step_gain=15,
        lose_once=False,
        loss_report=None,
        win_report=None,
        preferred_relic=None,
        mechanism_choices=None,
        claim_mechanism_id=1200001,
        piggy_trigger=None,
        cold_check_at_reward=None,
    ):
        assert node_id in self.open_nodes(), f'{node_id} not open: {self.open_nodes()}'
        cur = rt.select_battle_node(self.state, node_id, piggy_trigger=piggy_trigger)
        node_type = _node(cur, node_id)['node_type']

        if lose_once:
            self.bid += 1
            att = cur['next_attempt']
            bat_lost, loss_id = rt.prepare_battle(
                cur, battle_type=78, destination=node_id, battle_times=1, bid=self.bid, attempt=att,
            )
            after_loss, _ev_loss, loss_frames = rt.apply_battle_result(bat_lost, loss_id, 2, loss_report)
            self.preflight(loss_frames)
            assert after_loss['battle_attempt'] is None
            assert after_loss['battle_victory'] is None
            assert after_loss['room_passed_count'] == cur['room_passed_count']
            assert after_loss['mechanisms'] == cur['mechanisms']
            cur = after_loss

        self.bid += 1
        att = cur['next_attempt']
        bat_s, identity = rt.prepare_battle(
            cur, battle_type=78, destination=node_id, battle_times=1, bid=self.bid, attempt=att,
        )
        won_s, _evidence, win_frames = rt.apply_battle_result(bat_s, identity, 1, win_report)
        self.preflight(win_frames)
        self.state = won_s

        if node_type == 4:
            return won_s, identity  # Final boss resolved by finish_default_final_boss

        t_choices = self.sample_treasure_choices(node_type)
        want_relic = (node_type == 3) or (node_type == 2 and p301.has_active_relic(won_s, 1310017))
        r_choices = self.sample_relic_choices(preferred=preferred_relic) if want_relic else None
        rewarded = rt.prepare_battle_treasure_reward(
            won_s, t_choices, step_gain, self.collection_set, relic_choices=r_choices,
        )
        self.preflight(rt.battle_reward_notifications(won_s, rewarded))
        self.state = rewarded

        if cold_check_at_reward is not None:
            cold_check_at_reward(self, deepcopy(rewarded), t_choices[0])

        # Claim treasure head
        hits_thr = rewarded['attrs'][1] + rt._effective_step_gain(rewarded, step_gain) >= rewarded['attrs'][20]
        pass_mechs = (mechanism_choices or [1200001, 1200002, 1200003]) if (hits_thr and not want_relic) else None
        claimed, t_eff, t_frames = rt.claim_battle_treasure(
            rewarded, rewarded['pending']['revision'], t_choices[0], self.collection_set,
            mechanism_choices=pass_mechs,
        )
        self.preflight(t_frames)
        self._record_external_effect(f'battle_tr:{node_id}', t_eff)
        self.state = claimed

        if want_relic:
            assert claimed['pending']['kind'] == 'reward'
            assert claimed['pending']['payload']['reward_type'] == 'relic'
            r_pick = preferred_relic if preferred_relic in r_choices else r_choices[0]
            hits_thr_r = claimed['attrs'][1] + rt._effective_step_gain(claimed, step_gain) >= claimed['attrs'][20]
            pass_mechs_r = (mechanism_choices or [1200001, 1200002, 1200003]) if hits_thr_r else None
            r_intent = self.sample_relic_intent(r_pick)
            claimed_r, r_eff, r_frames = rt.claim_battle_relic(
                claimed, claimed['pending']['revision'], r_pick, self.collection_set,
                relic_intent=r_intent, mechanism_choices=pass_mechs_r,
            )
            self.preflight(r_frames)
            self._record_external_effect(f'battle_rl:{node_id}', r_eff)
            self.state = claimed_r

        if self.state['pending'] is not None and self.state['pending']['kind'] == 'mechanism':
            self._pick_mechanism(claim_mechanism_id)

        return self.state, identity

    def visit_shop(
        self,
        node_id,
        *,
        step_gain=15,
        discounts='auto',
        buy_indices=(1,),
        do_refresh=False,
        buy_after_refresh=(),
        mechanism_choices=None,
        claim_mechanism_id=1200001,
    ):
        assert node_id in self.open_nodes()
        before = self.state
        choices = self.sample_shop_choices()
        use_discounts = discounts
        if discounts == 'auto':
            use_discounts = [self.rng.randint(50, 90) for _ in range(4)] if '1200001' in before['mechanisms'] else None
        shop = rt.open_basic_shop(before, node_id, choices, step_gain, self.collection_set, discounts=use_discounts)
        self.preflight(rt.shop_open_notifications(shop, before=before))
        self.state = shop

        for idx in buy_indices:
            offer = self.state['pending']['payload']['offers'][idx - 1]
            r_intent = self.sample_relic_intent(offer['id']) if rules.ITEMS[str(offer['id'])]['type'] == 3 else None
            bought, b_eff, b_frames = rt.buy_basic_shop_item(
                self.state, self.state['pending']['revision'], idx, self.collection_set, relic_intent=r_intent,
            )
            self.preflight(b_frames)
            self._record_external_effect(f'shop_buy:{node_id}:{offer["id"]}', b_eff)
            self.state = bought

        if do_refresh:
            new_choices = self.sample_shop_choices()
            refreshed, _ref_eff, ref_frames = rt.refresh_basic_shop(
                self.state, self.state['pending']['revision'], new_choices, self.collection_set,
            )
            self.preflight(ref_frames)
            self.state = refreshed
            for idx in buy_after_refresh:
                offer = self.state['pending']['payload']['offers'][idx - 1]
                r_intent = self.sample_relic_intent(offer['id']) if rules.ITEMS[str(offer['id'])]['type'] == 3 else None
                bought2, b_eff2, b_frames2 = rt.buy_basic_shop_item(
                    self.state, self.state['pending']['revision'], idx, self.collection_set, relic_intent=r_intent,
                )
                self.preflight(b_frames2)
                self._record_external_effect(f'shop_buy2:{node_id}:{offer["id"]}', b_eff2)
                self.state = bought2

        before_leave = self.state
        hits_thr = before_leave['attrs'][1] + rt._effective_step_gain(before_leave, step_gain) >= before_leave['attrs'][20]
        left = rt.leave_basic_shop(
            before_leave, before_leave['pending']['revision'], 0,
            mechanism_choices=(mechanism_choices or [1200001, 1200002, 1200003]) if hits_thr else None,
            collection=self.collection_set,
        )
        self.preflight(rt.shop_leave_notifications(left, before=before_leave))
        self.state = left
        if self.state['pending'] is not None and self.state['pending']['kind'] == 'mechanism':
            self._pick_mechanism(claim_mechanism_id)
        return self.state

    def resolve_choice_event(
        self,
        node_id,
        preferred_options,
        *,
        finish_gain=15,
        extra_event=None,
        mechanism_choices=None,
        claim_mechanism_id=1200001,
        cross_run_context=None,
        cold_check_at_open=None,
    ):
        assert node_id in self.open_nodes()
        opened, _oe, f_open = rt.open_choice_event(
            self.state, node_id, extra_event=extra_event, cross_run_context=cross_run_context,
        )
        self.preflight(f_open)
        self.state = opened

        if cold_check_at_open is not None:
            cold_check_at_open(self, deepcopy(opened))

        step_idx = 0
        steps = 0
        while self.state.get('pending') is not None:
            steps += 1
            assert steps <= 25
            pend = self.state['pending']
            if pend['kind'] == 'mechanism':
                self._pick_mechanism(claim_mechanism_id)
                continue
            if pend['kind'] == 'battle':
                self.bid += 1
                att = self.state['next_attempt']
                b_s, b_id = rt.prepare_battle(
                    self.state, battle_type=78, destination=node_id, battle_times=1, bid=self.bid, attempt=att,
                )
                won_s, _evb, f_win = rt.apply_battle_result(b_s, b_id, 1, None)
                self.preflight(f_win)
                bp = pend['payload']
                if bp['reward_mode'] == 'program':
                    choices = self.sample_treasure_choices(1)
                    resolved, r_eff, r_frames = rt.resolve_event_battle(
                        won_s, choices=choices, collection=self.collection_set,
                        finish_gain=finish_gain, cross_run_context=cross_run_context,
                    )
                    self.preflight(r_frames)
                    self._record_external_effect(f'ev_bat_prog:{node_id}', r_eff)
                    hits_thr = (
                        not pend['queue']
                        and resolved['attrs'][1] + rt._effective_step_gain(resolved, finish_gain) >= resolved['attrs'][20]
                    )
                    claimed, c_eff, c_frames = rt.claim_battle_treasure(
                        resolved, resolved['pending']['revision'], choices[0], self.collection_set,
                        mechanism_choices=(mechanism_choices or [1200001, 1200002, 1200003]) if hits_thr else None,
                    )
                    self.preflight(c_frames)
                    self._record_external_effect(f'ev_bat_claim:{node_id}', c_eff)
                    self.state = claimed
                elif bp['resume_event_id'] > 0 or pend['queue']:
                    resolved, r_eff, r_frames = rt.resolve_event_battle(
                        won_s, collection=self.collection_set, cross_run_context=cross_run_context,
                    )
                    self.preflight(r_frames)
                    self._record_external_effect(f'ev_bat_res:{node_id}', r_eff)
                    self.state = resolved
                else:
                    hits_thr = won_s['attrs'][1] + rt._effective_step_gain(won_s, finish_gain) >= won_s['attrs'][20]
                    resolved, r_eff, r_frames = rt.resolve_event_battle(
                        won_s, finish_gain=finish_gain, collection=self.collection_set,
                        mechanism_choices=(mechanism_choices or [1200001, 1200002, 1200003]) if hits_thr else None,
                        cross_run_context=cross_run_context,
                    )
                    self.preflight(r_frames)
                    self._record_external_effect(f'ev_bat_end:{node_id}', r_eff)
                    self.state = resolved
                continue

            assert pend['kind'] == 'event'
            opts = pend['payload']['options']
            is_last_head = not pend['queue']
            if not opts:
                hits_thr = (
                    is_last_head
                    and self.state['attrs'][1] + rt._effective_step_gain(self.state, finish_gain) >= self.state['attrs'][20]
                )
                nxt, eff, frames = rt.choose_choice_event(
                    self.state, pend['revision'], 0,
                    cross_run_context=cross_run_context,
                    finish_gain=finish_gain if is_last_head else None,
                    mechanism_choices=(mechanism_choices or [1200001, 1200002, 1200003]) if hits_thr else None,
                    collection=self.collection_set,
                )
                self.preflight(frames)
                self._record_external_effect(f'ev_close:{node_id}', eff)
                self.state = nxt
                continue

            if callable(preferred_options):
                opt_id = preferred_options(self.state, opts, step_idx)
            elif step_idx < len(preferred_options) and preferred_options[step_idx] in opts:
                opt_id = preferred_options[step_idx]
            else:
                opt_id = opts[0]
            step_idx += 1
            intent = ev.build_event_intent(self.state, opt_id, rng=self.rng)
            closes_now = (
                opt_id not in ed.EVENT_BATTLE_OPTIONS
                and ev.effective_jump_event_id(opt_id) == 0
                and is_last_head
            )
            hits_thr = (
                closes_now
                and self.state['attrs'][1] + rt._effective_step_gain(self.state, finish_gain) >= self.state['attrs'][20]
            )
            nxt, eff, frames = rt.choose_choice_event(
                self.state, pend['revision'], opt_id,
                event_intent=intent, cross_run_context=cross_run_context,
                finish_gain=finish_gain if closes_now else None,
                mechanism_choices=(mechanism_choices or [1200001, 1200002, 1200003]) if hits_thr else None,
                collection=self.collection_set,
            )
            self.preflight(frames)
            self._record_external_effect(f'ev_opt:{node_id}:{opt_id}', eff)
            self.state = nxt

        return self.state

    def advance_to_next_floor(self, next_floor, overrides, *, cold_before_advance=False):
        f_intent = rt.floor_intent(next_floor, _build_floor_choices(next_floor, overrides=overrides))
        src_state = self.state
        if cold_before_advance:
            cold_in = _json_cold_roundtrip(src_state)
            with patch('random.Random.randint', _forbid_rng), \
                 patch('random.Random.choice', _forbid_rng), \
                 patch('random.Random.sample', _forbid_rng), \
                 patch('random.Random.random', _forbid_rng):
                cold_next = rt.advance_floor(cold_in, f_intent)
                cold_frames = rt.next_floor_notifications(cold_next)
            live_next = rt.advance_floor(deepcopy(src_state), f_intent)
            live_frames = rt.next_floor_notifications(live_next)
            assert cold_next == live_next
            assert cold_frames == live_frames
            self.state = live_next
            self.preflight(live_frames)
        else:
            nxt = rt.advance_floor(src_state, f_intent)
            self.preflight(rt.next_floor_notifications(nxt))
            self.state = nxt
        return self.state


class TestRogueTeamNaturalRun(unittest.TestCase):
    def setUp(self):
        self.codec = _load_codec()

    def test_natural_three_floor_route_a_full_loop_and_settlement(self):
        """Natural 1->2->3 run: battle loss/retry, HP/absent HP, 1200002 extra event, 1200001+1310054 shop, rest recruit, Ending 1, typed settlement."""
        drv = NaturalRunDriver(self.codec, seed=101, heroes=(1001, 1002))

        # The driver may choose a room from the existing room pools, but the
        # engine owns choice and graph validation. Invalid room params and a
        # caller-forged adjacency graph must both be rejected.
        invalid_room_choices = _build_floor_choices(1, overrides={
            302: {'node_type': 7, 'param': 999999},
        })
        with self.assertRaisesRegex(ValueError, 'rogue-floor-param-invalid'):
            rt.floor_intent(1, invalid_room_choices)
        valid_probe = rt.floor_intent(1, _build_floor_choices(1, overrides={}))
        forged_graph = deepcopy(valid_probe)
        forged_graph['nodes'][0]['next_id_list'].append(703)
        with self.assertRaisesRegex(ValueError, 'rogue-floor-intent-invalid'):
            rt.validate_floor_intent(forged_graph)

        f1_overrides = {
            302: {'node_type': 9, 'param': 40010},
            401: {'node_type': 7, 'param': 10040},
            502: {'node_type': 7, 'param': 10010},
            603: {'node_type': 5, 'param': 0},
        }
        drv.start(f1_overrides)
        self.assertEqual(drv.open_nodes(), [102, 104])

        # Cold-copy check #1 at Battle Reward pending (node 102)
        def _cold_reward_check(d, reward_snap, first_treasure):
            # Reject stale revision / wrong pending action / wrong node / premature advance_floor cleanly
            before = deepcopy(reward_snap)
            with self.assertRaises(ValueError):
                rt.claim_battle_treasure(reward_snap, reward_snap['pending']['revision'] - 1, first_treasure, d.collection_set)
            with self.assertRaises(ValueError):
                rt.authorize_pending_action(reward_snap, 'event_option', reward_snap['pending']['revision'], 0)
            with self.assertRaises(ValueError):
                rt.select_battle_node(reward_snap, 201)
            f2_probe = rt.floor_intent(2, _build_floor_choices(2, overrides={}))
            with self.assertRaises(ValueError):
                rt.advance_floor(reward_snap, f2_probe)
            self.assertEqual(reward_snap, before)

            cold = _json_cold_roundtrip(reward_snap)
            with patch('random.Random.randint', _forbid_rng), \
                 patch('random.Random.choice', _forbid_rng), \
                 patch('random.Random.sample', _forbid_rng), \
                 patch('random.Random.random', _forbid_rng):
                c_res, c_eff, c_fr = rt.claim_battle_treasure(cold, cold['pending']['revision'], first_treasure, d.collection_set)
                c_init = rt.initialization_notifications({'active': cold})
            l_res, l_eff, l_fr = rt.claim_battle_treasure(deepcopy(reward_snap), reward_snap['pending']['revision'], first_treasure, d.collection_set)
            self.assertEqual(c_res, l_res)
            self.assertEqual(c_eff, l_eff)
            self.assertEqual(c_fr, l_fr)
            rt.preflight_frames(d.codec, c_init, d.seq)
            rt.preflight_frames(d.codec, c_fr, d.seq)

        # Floor 1 Col 1 (102): loss+retry + stale attempt/bid guard + explicit team HP ModeReport + Cold check #1
        # First verify wrong bid / stale attempt rejection
        s_sel = rt.select_battle_node(drv.state, 102)
        b_try, id_try = rt.prepare_battle(s_sel, battle_type=78, destination=102, battle_times=1, bid=999, attempt=s_sel['next_attempt'])
        wrong_id = dict(id_try, bid=id_try['bid'] + 1)
        snap_b = deepcopy(b_try)
        with self.assertRaises(ValueError):
            rt.apply_battle_result(b_try, wrong_id, 1, None)
        self.assertEqual(b_try, snap_b)

        # Win 102 via driver (loss first, then ModeReport explicit team HP -> 7500/8800)
        win_hp_report = {
            'record_data_ids': [101],
            'record_data_numbers': [12],
            'resurrect_times': 0,
            'characters': [{'hero_id': 1001, 'hp': 750, 'max_hp': 1000}, {'hero_id': 1002, 'hp': 880, 'max_hp': 1000}],
        }
        drv.enter_and_win_battle(102, step_gain=15, lose_once=True, win_report=win_hp_report, cold_check_at_reward=_cold_reward_check)
        self.assertEqual([(h['hero_id'], h['hp_ratio']) for h in drv.state['heroes']], [(1001, 7500), (1002, 8800)])
        self.assertEqual(drv.state['room_passed_count'], 1)
        self.assertEqual(drv.open_nodes(), [201, 203])

        # Stale attempt guard on next battle
        with self.assertRaises(ValueError):
            rt.prepare_battle(rt.select_battle_node(drv.state, 201), battle_type=78, destination=201, battle_times=1, bid=888, attempt=1)

        # Floor 1 Col 2 (201): Elite with absent HP report -> HP (7500, 8800) preserved, no inferred full HP or damage!
        drv.enter_and_win_battle(201, step_gain=15, win_report=None)
        self.assertEqual([(h['hero_id'], h['hp_ratio']) for h in drv.state['heroes']], [(1001, 7500), (1002, 8800)])
        self.assertEqual(drv.state['room_passed_count'], 2)

        # Floor 1 Col 3 (302): Surprise 40010 -> 400101 (+50 step -> 80) -> 40011 -> close (+15 -> 95)
        self.assertIn(302, drv.open_nodes())
        o_sup, _se, f_sup = rt.open_surprise_event(drv.state, 302)
        drv.preflight(f_sup)
        c_sup, _se2, f_sup2 = rt.choose_surprise_event(o_sup, o_sup['pending']['revision'], 400101)
        drv.preflight(f_sup2)
        d_sup, _se3, f_sup3 = rt.choose_surprise_event(c_sup, c_sup['pending']['revision'], 0, finish_gain=15)
        drv.preflight(f_sup3)
        drv.state = d_sup
        self.assertEqual(drv.state['attrs'][1], 95)
        self.assertEqual(drv.state['room_passed_count'], 3)

        # Floor 1 Col 4 (401): Choice 10040 -> 100402 -> 10042 -> 100421 (+200 gold total -> 420; leaf option closes with gain 10 -> 105 >= 100) -> Threshold #1! Pick 1200002
        o_ch4, _ce4, f_ch4 = rt.open_choice_event(drv.state, 401)
        drv.preflight(f_ch4)
        c_ch4, _ce4b, f_ch4b = rt.choose_choice_event(o_ch4, o_ch4['pending']['revision'], 100402)
        drv.preflight(f_ch4b)
        m_ch4, _ce4c, f_ch4c = rt.choose_choice_event(
            c_ch4, c_ch4['pending']['revision'], 100421,
            finish_gain=10, mechanism_choices=[1200001, 1200002, 1200003],
        )
        drv.preflight(f_ch4c)
        # While pending.kind == 'mechanism', step must NOT be incremented and advance_floor must fail
        self.assertEqual(m_ch4['pending']['kind'], 'mechanism')
        self.assertEqual(m_ch4['room_passed_count'], 3)
        snap_m = deepcopy(m_ch4)
        with self.assertRaises(ValueError):
            rt.advance_floor(m_ch4, rt.floor_intent(2, _build_floor_choices(2, overrides={})))
        self.assertEqual(m_ch4, snap_m)

        claimed_m1, m1_eff, f_m1 = rt.claim_threshold_mechanism(m_ch4, m_ch4['pending']['revision'], 1200002, drv.collection_set)
        drv.preflight(f_m1)
        drv._record_external_effect('f1_mech_1200002', m1_eff)
        drv.state = claimed_m1
        self.assertEqual(drv.state['attrs'][1], 5)
        self.assertEqual(drv.state['mech_total'], 105)
        self.assertEqual(drv.state['room_passed_count'], 4)
        self.assertIn('1200002', drv.state['mechanisms'])

        # Floor 1 Col 5 (502): Choice 10010 WITH 1200002 active -> requires extra_event, consumes 1200002, only final head steps!
        snap_pre502 = deepcopy(drv.state)
        with self.assertRaises(ValueError):
            rt.open_choice_event(drv.state, 502)
        self.assertEqual(drv.state, snap_pre502)

        o_502, _oe5, f_o5 = rt.open_choice_event(drv.state, 502, extra_event=10040)
        drv.preflight(f_o5)
        self.assertNotIn('1200002', o_502['mechanisms'])
        self.assertEqual(len(o_502['pending']['queue']), 1)

        # Cold-copy check #2 at Event pending head (zero-RNG replay & initialization render)
        cold_ev = _json_cold_roundtrip(o_502)
        intent_502 = ev.build_event_intent(o_502, 100101, rng=drv.rng)
        with patch('random.Random.randint', _forbid_rng), \
             patch('random.Random.choice', _forbid_rng), \
             patch('random.Random.sample', _forbid_rng), \
             patch('random.Random.random', _forbid_rng):
            cold_c, cold_ce, cold_cf = rt.choose_choice_event(cold_ev, cold_ev['pending']['revision'], 100101, event_intent=intent_502)
            cold_render = rt.initialization_notifications({'active': cold_ev})
        live_c, live_ce, live_cf = rt.choose_choice_event(o_502, o_502['pending']['revision'], 100101, event_intent=intent_502)
        self.assertEqual(cold_c, live_c)
        self.assertEqual(cold_ce, live_ce)
        self.assertEqual(cold_cf, live_cf)
        rt.preflight_frames(self.codec, cold_render, drv.seq)

        drv.preflight(live_cf)
        # Wrong pending-head / opt 0 guard on non-empty options
        with self.assertRaises(ValueError):
            rt.choose_choice_event(live_c, live_c['pending']['revision'], 100401)  # 10011 has no options!
        c2_502, _e2, f2_502 = rt.choose_choice_event(live_c, live_c['pending']['revision'], 0)
        drv.preflight(f2_502)
        # First head promoted to queued 10040: step count MUST NOT increment yet!
        self.assertEqual(c2_502['room_passed_count'], 4)
        self.assertEqual(c2_502['pending']['payload']['event_id'], 10040)

        c3_502, _e3, f3_502 = rt.choose_choice_event(c2_502, c2_502['pending']['revision'], 100402)
        drv.preflight(f3_502)
        done_502, _e4, f4_502 = rt.choose_choice_event(c3_502, c3_502['pending']['revision'], 100421, finish_gain=15)
        drv.preflight(f4_502)
        drv.state = done_502
        self.assertEqual(drv.state['room_passed_count'], 5)
        self.assertEqual(drv.state['attrs'][6], 520)

        # Floor 1 Col 6 (603): Basic Shop (buy cheap slot, verify sold guard, leave)
        drv.visit_shop(603, step_gain=15, buy_indices=(1,))
        self.assertEqual(drv.state['room_passed_count'], 6)

        # Floor 1 Col 7 (703): Boss 4101301 -> pick Boss Relic 1310054 (unlocks shop refresh on Floor 2!)
        drv.enter_and_win_battle(703, step_gain=15, preferred_relic=1310054)
        self.assertEqual(drv.state['room_passed_count'], 7)
        self.assertIn(1310054, drv.state['other_items'])
        self.assertGreater(drv.state['attrs'].get(30, 0), 0)

        # Floor Switch 1 -> 2 with wrong-floor rejection + Cold-copy check #3 (zero RNG)
        with self.assertRaises(ValueError):
            rt.advance_floor(drv.state, rt.floor_intent(3, _build_floor_choices(3, overrides={})))
        f2_overrides = {
            302: {'node_type': 6, 'param': 50010},
            401: {'node_type': 7, 'param': 10040},
            502: {'node_type': 5, 'param': 0},
            603: {'node_type': 6, 'param': 50010},
        }
        drv.advance_to_next_floor(2, f2_overrides, cold_before_advance=True)
        self.assertEqual(drv.state['floor'], 2)
        # room_passed_count is run-cumulative in APC service; advancing a floor
        # replaces the graph and keeps room/relic interval history intact.
        self.assertEqual(drv.state['room_passed_count'], 7)

        # Floor 2: 102 -> 201 -> 302 (Rest Recruit!) -> 401 -> 502 (Shop w/ 1200001 + 1310054 refresh!) -> 603 -> 703 Boss
        drv.enter_and_win_battle(102, step_gain=15)
        self.assertEqual(drv.state['room_passed_count'], 8)
        drv.enter_and_win_battle(201, step_gain=15)
        self.assertEqual(drv.state['room_passed_count'], 9)

        # Floor 2 Col 3 (302): Rest 50010 -> 500101 -> recruit [1003] -> 50011 -> 500112 -> 50012 -> 0
        self.assertEqual([(h['hero_id'], h['hp_ratio']) for h in drv.state['heroes']], [(1001, 7500), (1002, 8800)])
        o_rest, _, f_r1 = rt.open_rest_event(drv.state, 302)
        drv.preflight(f_r1)
        c_rec, _, f_r2 = rt.choose_rest_event(
            o_rest, o_rest['pending']['revision'], 500101,
            recruit_candidates=[1003, 1004], recruit_step_gain=15,
        )
        drv.preflight(f_r2)
        self.assertEqual([(h['hero_id'], h['hp_ratio']) for h in c_rec['heroes']], [(1001, 10000), (1002, 10000)])
        r_joined, _, f_r3 = rt.recruit_rest_heroes(c_rec, c_rec['pending']['revision'], [1003])
        drv.preflight(f_r3)
        self.assertEqual([h['hero_id'] for h in r_joined['heroes']], [1001, 1002, 1003])
        self.assertEqual(r_joined['room_passed_count'], 9)  # recruit is not a completed room
        # 50011 -> 500112 (upgrade 1 rare-1 treasure, if eligible) or 500111
        up_opts = r_joined['pending']['payload']['options']
        pick_r_opt = 500112 if (500112 in up_opts and ev.evaluate_option(r_joined, 500112) is True) else up_opts[-1]
        ei_r = ev.build_event_intent(r_joined, pick_r_opt, rng=drv.rng)
        u_rest, _, f_r4 = rt.choose_rest_event(r_joined, r_joined['pending']['revision'], pick_r_opt, event_intent=ei_r)
        drv.preflight(f_r4)
        done_rest, _, f_r5 = rt.choose_rest_event(u_rest, u_rest['pending']['revision'], 0, finish_gain=15)
        drv.preflight(f_r5)
        drv.state = done_rest
        self.assertEqual(drv.state['room_passed_count'], 10)

        # Floor 2 Col 4 (401): Choice 10040 (+200 gold) -> naturally crosses >= 100 -> Threshold #2! Pick 1200001 (Shop Discount!)
        mech_before_2 = drv.state['mech_total']
        drv.resolve_choice_event(401, [100402, 100421], finish_gain=15, claim_mechanism_id=1200001)
        self.assertEqual(drv.state['room_passed_count'], 11)
        self.assertIn('1200001', drv.state['mechanisms'])
        self.assertEqual(drv.state['mech_total'], mech_before_2 + 15)
        self.assertEqual(drv.state['attrs'][1], (mech_before_2 + 15) % 100)

        # Floor 2 Col 5 (502): Shop with 1200001 Discount AND 1310054 Refresh!
        shop_choices_2 = drv.sample_shop_choices()
        snap_s502 = deepcopy(drv.state)
        with self.assertRaises(ValueError):
            rt.open_basic_shop(drv.state, 502, shop_choices_2, 15, drv.collection_set, discounts=None)
        self.assertEqual(drv.state, snap_s502)

        before_s502 = drv.state
        shop_502 = rt.open_basic_shop(before_s502, 502, shop_choices_2, 15, drv.collection_set, discounts=[50, 60, 75, 90])
        drv.preflight(rt.shop_open_notifications(shop_502, before=before_s502))
        gold_before_buy = shop_502['attrs'][6]
        expected_slot1_cost = p301.compute_shop_price(
            shop_choices_2[0], 1, shop_502['attrs'], 50,
            has_discount_mechanism=True,
        )
        bought_502, b_eff_502, f_buy_502 = rt.buy_basic_shop_item(shop_502, shop_502['pending']['revision'], 1, drv.collection_set)
        drv.preflight(f_buy_502)
        drv._record_external_effect(f'f2_shop_buy:{shop_choices_2[0]}', b_eff_502)
        self.assertEqual(gold_before_buy - bought_502['attrs'][6], expected_slot1_cost)

        # Sold slot cannot be bought again (zero mutation)
        snap_bought = deepcopy(bought_502)
        with self.assertRaises(ValueError):
            rt.buy_basic_shop_item(bought_502, bought_502['pending']['revision'], 1, drv.collection_set)
        self.assertEqual(bought_502, snap_bought)

        # Refresh shop using 1310054 unlocked on Floor 1 Boss -> buy refreshed slot -> leave cleanly
        drv.state = bought_502
        refresh_choices_2 = drv.sample_shop_choices()
        ref_502, ref_eff_502, f_ref_502 = rt.refresh_basic_shop(
            bought_502, bought_502['pending']['revision'], refresh_choices_2, drv.collection_set,
        )
        drv.preflight(f_ref_502)
        self.assertEqual(ref_eff_502['refresh_cost'], 20)
        self.assertEqual(ref_502['pending']['payload']['refresh_times'], 1)
        self.assertEqual(ref_502['pending']['payload']['refresh_cost'], 40)
        bought2_502, b_eff2_502, f_buy2_502 = rt.buy_basic_shop_item(ref_502, ref_502['pending']['revision'], 1, drv.collection_set)
        drv.preflight(f_buy2_502)
        drv._record_external_effect(f'f2_shop_buy2:{refresh_choices_2[0]}', b_eff2_502)
        left_502 = rt.leave_basic_shop(bought2_502, bought2_502['pending']['revision'], 0, collection=drv.collection_set)
        drv.preflight(rt.shop_leave_notifications(left_502, before=bought2_502))
        drv.state = left_502
        self.assertNotIn('1200001', drv.state['mechanisms'])
        self.assertEqual(drv.state['room_passed_count'], 12)

        # Floor 2 Col 6 (603): Rest 50010 -> 500102 -> 50013 -> 500131 (+1 revive) -> 50012 -> 0
        o_r6, _, f_r61 = rt.open_rest_event(drv.state, 603)
        drv.preflight(f_r61)
        p_13, _, f_r62 = rt.choose_rest_event(o_r6, o_r6['pending']['revision'], 500102, follow_event_id=50013)
        drv.preflight(f_r62)
        p_12, _, f_r63 = rt.choose_rest_event(p_13, p_13['pending']['revision'], 500131)
        drv.preflight(f_r63)
        self.assertEqual(p_12['attrs'][4], 1)
        self.assertEqual(p_12['pending']['payload']['event_id'], 50012)
        d_r6, _, f_r64 = rt.choose_rest_event(p_12, p_12['pending']['revision'], 0, finish_gain=15)
        drv.preflight(f_r64)
        drv.state = d_r6
        self.assertEqual(drv.state['room_passed_count'], 13)

        # Floor 2 Col 7 (703): Boss 4102301 -> Boss Relic 1310018
        drv.enter_and_win_battle(703, step_gain=15, preferred_relic=1310018)
        self.assertEqual(drv.state['room_passed_count'], 14)

        # Floor Switch 2 -> 3
        f3_overrides = {
            302: {'node_type': 7, 'param': 10080},
            401: {'node_type': 7, 'param': 30060},
            502: {'node_type': 7, 'param': 20070},
        }
        drv.advance_to_next_floor(3, f3_overrides, cold_before_advance=True)
        self.assertEqual(drv.state['floor'], 3)
        self.assertEqual(drv.state['room_passed_count'], 14)

        # Floor 3: 102 -> 201 -> 302 (10080 -> Threshold #3) -> 401 (30060) -> 502 (20070) -> 603 (60010 Ending 1) -> 703 (4103301)
        drv.enter_and_win_battle(102, step_gain=15)
        self.assertEqual(drv.state['room_passed_count'], 15)
        drv.enter_and_win_battle(201, step_gain=15)
        self.assertEqual(drv.state['room_passed_count'], 16)
        drv.resolve_choice_event(302, [100802], finish_gain=15, claim_mechanism_id=1200001)
        self.assertEqual(drv.state['room_passed_count'], 17)
        drv.resolve_choice_event(401, [300601], finish_gain=15)
        self.assertEqual(drv.state['room_passed_count'], 18)
        drv.resolve_choice_event(502, [200702], finish_gain=15)
        self.assertEqual(drv.state['room_passed_count'], 19)

        # Col 6 (603): Ending 60010 -> 600101 (Ending 1) -> 60011 -> 0 -> opens 703 with 4103301
        self.assertEqual(drv.open_nodes(), [603])
        o_end, _, f_e1 = rt.open_ending_event(drv.state, 603, cross_run_context=_zero_cross_run_context())
        drv.preflight(f_e1)
        c_end, _, f_e2 = rt.choose_ending_event(o_end, o_end['pending']['revision'], 600101, cross_run_context=_zero_cross_run_context())
        drv.preflight(f_e2)
        d_end, _, f_e3 = rt.choose_ending_event(c_end, c_end['pending']['revision'], 0, finish_gain=15, cross_run_context=_zero_cross_run_context())
        drv.preflight(f_e3)
        drv.state = d_end
        self.assertEqual(drv.state['room_passed_count'], 20)
        self.assertEqual(drv.state['ending_id'], 1)
        self.assertEqual(_node(drv.state, 703)['param'], 4103301)
        self.assertEqual(drv.open_nodes(), [703])

        # Col 7 (703): Final Boss 4103301 -> finish -> confirm -> settlement + duplicate rejection
        won_f3, id_f3 = drv.enter_and_win_battle(703)
        self.assertEqual(id_f3['stage'], 4103301)
        before_fin = deepcopy(won_f3)
        ended = rt.finish_default_final_boss(won_f3, 15, collection=drv.collection_set)
        drv.preflight(rt.final_boss_notifications(ended, before=before_fin))
        self.assertEqual(ended['phase'], 'ending_plot')
        drv.state = ended
        self.assertEqual(drv.state['room_passed_count'], 21)

        # Premature settlement before ending_plot confirmation must fail
        with self.assertRaises(ValueError):
            rt.prepare_default_settlement(drv.metadata, 1700002500, drv.collection_map, drv.new_collection, 1)

        ready = rt.confirm_default_ending_plot(drv.state)
        drv.preflight(rt.ending_next_notifications(ready))
        drv.state = ready

        settled_meta, report, settle_eff = rt.prepare_default_settlement(
            drv.metadata, 1700002500, drv.collection_map, drv.new_collection, 1,
        )
        drv.preflight([(88307, report)])
        drv._record_external_effect('settlement', settle_eff)

        self.assertIsNone(settled_meta['active'])
        self.assertEqual(report['result'], 0)
        self.assertEqual(report['total_time'], 1500)
        self.assertEqual(set(settle_eff), {
            'receipt_identity', 'wallet_rewards', 'point_delta',
            'max_difficulty', 'ending_id', 'requires_permanent_report_index',
        })
        self.assertEqual(settle_eff['receipt_identity'], {'save_id': _SAVE_ID, 'run_id': 21})
        self.assertEqual(settle_eff['ending_id'], 1)
        self.assertEqual(settle_eff['max_difficulty'], 2)
        self.assertTrue(settle_eff['requires_permanent_report_index'])
        self.assertEqual({w['id'] for w in settle_eff['wallet_rewards']}, {70, 71})
        self.assertGreater(settle_eff['point_delta'], 3000)
        self.assertEqual(report['unlock_collection'], sorted(drv.new_collection))
        self.assertEqual(dict((row['type'], row['item_list']) for row in report['collection_list']).get(5), [1])
        self.assertEqual(drv.external_effects[-1]['tag'], 'settlement')
        self.assertTrue(any(e['effect'].get('collection_add') == 1310054 for e in drv.external_effects))

        # Duplicate settlement is rejected fail-closed with zero mutation
        snap_settled = deepcopy(settled_meta)
        with self.assertRaises(ValueError):
            rt.prepare_default_settlement(settled_meta, 1700002500, drv.collection_map, drv.new_collection, 1)
        self.assertEqual(settled_meta, snap_settled)

    def test_natural_three_floor_route_b_surprise_1200004_1200003_event_battle_final_wrap(self):
        """Natural 1->2->3 alternate route: event->battle (30070), 1200004 on 40020, 40040/40060/40050 surprise, 403/400402/10090 fail-closed, 1200003 across floors + revive + final boss threshold auto-wrap."""
        drv = NaturalRunDriver(self.codec, seed=202, heroes=(1001, 1002))

        f1_overrides = {
            304: {'node_type': 9, 'param': 40010},
            405: {'node_type': 7, 'param': 30070},
            504: {'node_type': 9, 'param': 40020},
            603: {'node_type': 6, 'param': 50010},
        }
        drv.start(f1_overrides, started_at=1700010000)
        # Col 1 (104) -> Col 2 (203) -> Col 3 (304)
        drv.enter_and_win_battle(104, step_gain=15)
        drv.enter_and_win_battle(203, step_gain=15)

        o_s3, _, f_s3a = rt.open_surprise_event(drv.state, 304)
        drv.preflight(f_s3a)
        c_s3, _, f_s3b = rt.choose_surprise_event(o_s3, o_s3['pending']['revision'], 400101)
        drv.preflight(f_s3b)
        d_s3, _, f_s3c = rt.choose_surprise_event(c_s3, c_s3['pending']['revision'], 0, finish_gain=10)
        drv.preflight(f_s3c)
        drv.state = d_s3
        self.assertEqual(drv.state['attrs'][1], 90)

        # Col 4 (405): Event->Battle 30070 -> 300701 -> wins battle -> crosses >= 100 -> Threshold #1 picks 1200004!
        drv.resolve_choice_event(
            405, [300701], finish_gain=15,
            mechanism_choices=[1200001, 1200003, 1200004], claim_mechanism_id=1200004,
        )
        self.assertIn('1200004', drv.state['mechanisms'])
        self.assertEqual(drv.state['attrs'][1], 5)

        # Col 5 (504): Surprise 40020 triggers 1200004 ONCE (action 1008 = [301, 1])!
        snap_504 = deepcopy(drv.state)
        with self.assertRaises(ValueError):
            rt.open_surprise_event(drv.state, 504, chosen_relic=None)
        self.assertEqual(drv.state, snap_504)

        cand_301 = p301.pool301_candidates(drv.state['other_items'])
        # Pick 1310014 (+2 revive attrs[4]) or clean deterministic choice; pick 1310014 on Boss 703 and another cleanly here
        picked_r1 = cand_301[0]
        r_intent1 = drv.sample_relic_intent(picked_r1)
        o_504, eff_1200004, f_504a = rt.open_surprise_event(
            drv.state, 504, chosen_relic=picked_r1, relic_intent=r_intent1, collection=drv.collection_set,
        )
        drv.preflight(f_504a)
        drv._record_external_effect('f1_surprise_1200004', eff_1200004)
        self.assertTrue(eff_1200004['consumed_1200004'])
        self.assertEqual(eff_1200004['action_1008'], [301, 1])
        self.assertEqual(eff_1200004['rewarded_relic'], picked_r1)
        self.assertNotIn('1200004', o_504['mechanisms'])
        self.assertIn(picked_r1, o_504['other_items'])

        intent_400201 = ev.build_event_intent(o_504, 400201, rng=drv.rng)
        c_504, eff_504b, f_504b = rt.choose_surprise_event(
            o_504, o_504['pending']['revision'], 400201,
            event_intent=intent_400201, collection=drv.collection_set,
        )
        drv.preflight(f_504b)
        drv._record_external_effect('f1_surprise_400201', eff_504b)
        d_504, _, f_504c = rt.choose_surprise_event(c_504, c_504['pending']['revision'], 0, finish_gain=15)
        drv.preflight(f_504c)
        drv.state = d_504  # attrs[1] = 20

        # Col 6 (603): Rest 50010 -> 500102 -> 50013 -> 500131 (+1 revive) -> 50012 -> 0 (finish_gain=15 -> 35)
        o_r6, _, fr1 = rt.open_rest_event(drv.state, 603)
        drv.preflight(fr1)
        p13, _, fr2 = rt.choose_rest_event(o_r6, o_r6['pending']['revision'], 500102, follow_event_id=50013)
        drv.preflight(fr2)
        p12, _, fr3 = rt.choose_rest_event(p13, p13['pending']['revision'], 500131)
        drv.preflight(fr3)
        dr6, _, fr4 = rt.choose_rest_event(p12, p12['pending']['revision'], 0, finish_gain=15)
        drv.preflight(fr4)
        drv.state = dr6  # attrs[1] = 35

        # Col 7 (703): Floor 1 Boss -> picks 1310014 (+2 revive -> total >= 3) & finishes Floor 1 (attrs[1] = 50)
        drv.enter_and_win_battle(703, step_gain=15, preferred_relic=1310014)
        self.assertGreaterEqual(drv.state['attrs'][4], 2)

        # Advance 1 -> 2 (Floor 2 tests 40040 with its missing-jump option hidden, 403=60020 fail-closed, 40060, 1200003 threshold on 603 shop + loss on Boss!)
        f2_overrides = {
            302: {'node_type': 9, 'param': 40040},
            401: {'node_type': 9, 'param': 40060},
            502: {'node_type': 7, 'param': 10040},
            603: {'node_type': 5, 'param': 0},
        }
        drv.advance_to_next_floor(2, f2_overrides)

        # Floor 2 Col 1 (102): 50 + 15 = 65; Col 2 (203): 65 + 15 = 80
        drv.enter_and_win_battle(102, step_gain=15)
        drv.enter_and_win_battle(203, step_gain=15)
        self.assertEqual(drv.state['attrs'][1], 80)

        # Floor 2 Col 3 (302): Surprise 40040 (without 1200004!)
        self.assertIn(302, drv.open_nodes())
        snap_pre_sup2 = deepcopy(drv.state)
        with self.assertRaises(ValueError):
            rt.open_surprise_event(drv.state, 302, chosen_relic=p301.pool301_candidates(drv.state['other_items'])[0])
        self.assertEqual(drv.state, snap_pre_sup2)

        o_40040, eff_s2, fs2a = rt.open_surprise_event(drv.state, 302)
        drv.preflight(fs2a)
        self.assertFalse(eff_s2['consumed_1200004'])
        # The frozen option still targets missing event 40042, but it is omitted from the pending list.
        self.assertNotIn(400402, o_40040['pending']['payload']['options'])
        self.assertEqual(ev.effective_jump_event_id(400402), 40042)
        self.assertNotIn(40042, ed.EVENTS)
        snap_40040 = deepcopy(o_40040)
        with self.assertRaisesRegex(ValueError, 'rogue-pending-action-invalid'):
            rt.choose_surprise_event(o_40040, o_40040['pending']['revision'], 400402)
        self.assertEqual(o_40040, snap_40040)
        with self.assertRaisesRegex(ValueError, 'rogue-event-jump-missing:40042'):
            ev.validate_option_semantics(400402)

        c_40040, _, fs2b = rt.choose_surprise_event(o_40040, o_40040['pending']['revision'], 400401)
        drv.preflight(fs2b)
        d_40040, _, fs2c = rt.choose_surprise_event(c_40040, c_40040['pending']['revision'], 0, finish_gain=10)
        drv.preflight(fs2c)
        drv.state = d_40040  # attrs[1] = 90
        self.assertIn(401, drv.open_nodes())
        self.assertIn(403, drv.open_nodes())

        # Node 403 (node_type=8, param=60020) is open from 302 -> verify fail-closed cleanly with zero mutation before entering 401!
        snap_before_403 = deepcopy(drv.state)
        with self.assertRaises(ValueError):
            rt.open_ending_event(drv.state, 403, cross_run_context=_zero_cross_run_context())
        with self.assertRaises(ValueError):
            rt.open_choice_event(drv.state, 403, cross_run_context=_zero_cross_run_context())
        self.assertEqual(drv.state, snap_before_403)

        # Wait: let's hit 1200003 right at Floor 2 Col 4 (401 -> gain 10 -> 100 >= 100),
        # or Floor 2 Col 6 Shop (603 -> wraps to 10, so Floor 3 reaches 95 before 703!).
        # Let's check: Col 4 (401) finish_gain=15 -> 90 + 15 = 105 >= 100 -> Threshold #2 triggers at Col 4!
        # Wait: if Col 4 picks 1200003, then 401->0 (+15->5), 502 (+15->20), 603 (+15->35), 703 Boss (+15->50).
        # Then F3 starts at 50: 102 (+15->65), 201 (+15->80), 302 (+10->90) -> wraps to 0 on 401!
        # Instead, if Col 4 (401, 40060) uses step? Wait step min is 10, 90+10=100! So Threshold #2 ALWAYS triggers at 401!
        # Then 401 wraps 90+10-100 = 0! Look:
        # 401 -> 0!
        # 502 (+15) -> 15
        # 603 (+15) -> 30
        # 703 Boss (+15) -> 45
        # F3 102 (+15) -> 60
        # F3 201 (+15) -> 75
        # What if 502 uses 10050 (100503 gives +25 step!)?
        # Let's check!!
        # 401 wraps to 0 (picks 1200003? Wait 1200003 lasts 2 wins: F2 703 + F3 102!).
        # Then 502 (or 401) -> 0: 502 (+10) = 10, 603 (+10) = 20, 703 (+15) = 35, F3 102 (+15) = 50, F3 201 (+15) = 65,
        # F3 302 Surprise 40050 (+10) = 75, F3 401 Surprise 40060 (+10) = 85, F3 502 Choice 20070 (+10) = 95,
        # F3 603 Ending 60010? Wait 603 needs +10 -> 95+10=105 triggers threshold on 603 unless attrs[1] is 85 before 603!
        # Simple!! Give 502 finish_gain=10 (so 10), 603 step_gain=10 (20), 703 step_gain=15 (35),
        # F3: 102 (+10 -> 45), 201 (+10 -> 55), 302 (+10 -> 65), 401 (+10 -> 75), 502 (+10 -> 85),
        # 603 Ending (+10 -> 95), 703 Final Boss (+15 -> 110 >= 100 -> FINAL BOSS AUTO-WRAP)!
        # WAIT A SECOND!! CHECK THAT MATH:
        # Start of F3 after F2 Boss 703: 35.
        # 102 (+10) = 45
        # 201 (+10) = 55
        # 302 (+10) = 65
        # 401 (+10) = 75
        # 502 (+10) = 85
        # 603 (+10) = 95
        # 703 (+15) = 110 >= 100!! EVERY step gain is legal [10..15]!

        # Col 4 (401): Floor 2 Surprise 40060 -> 400603 -> 40065 -> 0 (gain 10 -> 100 >= 100 -> Threshold #2 picks 1200003!)
        o_40060, _, f46a = rt.open_surprise_event(drv.state, 401)
        drv.preflight(f46a)
        c_40060, _, f46b = rt.choose_surprise_event(o_40060, o_40060['pending']['revision'], 400603)
        drv.preflight(f46b)
        m_40060, _, f46c = rt.choose_surprise_event(
            c_40060, c_40060['pending']['revision'], 0,
            finish_gain=10, mechanism_choices=[1200001, 1200002, 1200003],
        )
        drv.preflight(f46c)
        drv.state = m_40060
        drv._pick_mechanism(1200003)
        self.assertEqual(drv.state['attrs'][1], 0)
        self.assertEqual(drv.state['mechanisms']['1200003']['remaining'], 2)
        base_15 = drv.state['attrs'][15] - 20
        base_16 = drv.state['attrs'][16] - 20
        base_17 = drv.state['attrs'][17] - 20

        # Col 5 (502): Choice 10040 -> 100402 -> 0 (finish_gain=10 -> attrs[1]=10); 1200003 stays at remaining=2
        drv.resolve_choice_event(502, [100402], finish_gain=10)
        self.assertEqual(drv.state['mechanisms']['1200003']['remaining'], 2)

        # Col 6 (603): Shop (step_gain=10 -> attrs[1]=20)
        drv.visit_shop(603, step_gain=10, buy_indices=(1,))
        self.assertEqual(drv.state['attrs'][1], 20)
        self.assertEqual(drv.state['mechanisms']['1200003']['remaining'], 2)

        # Col 7 (703): Floor 2 Boss 4102301 -> loss ONCE (1200003 NOT consumed!), retry & win with resurrect_times=1, pick 1310008!
        revives_before = drv.state['attrs'][4]
        drv.enter_and_win_battle(
            703,
            step_gain=15,
            lose_once=True,
            win_report={'resurrect_times': 1},
            preferred_relic=1310008,  # modifies attrs 10(-1), 16(+20), 17(+30) so revocation accuracy is directly asserted!
        )
        # Apply_battle_result consumes 1 revive (-1), Boss prepare_battle_treasure_reward / relic 1310014 rule
        self.assertEqual(drv.state['attrs'][4], revives_before - 1)  # resurrect_times=1 consumes 1 revive (1310014 grants +2 once)
        self.assertEqual(drv.state['mechanisms']['1200003']['remaining'], 1)
        self.assertEqual(drv.state['attrs'][1], 35)
        self.assertIn(1310008, drv.state['other_items'])

        # Advance Floor 2 -> 3 carrying 1200003 (remaining=1) across floors!
        f3_overrides = {
            302: {'node_type': 9, 'param': 40050},
            401: {'node_type': 9, 'param': 40060},
            502: {'node_type': 7, 'param': 20070},
        }
        drv.advance_to_next_floor(3, f3_overrides)
        self.assertEqual(drv.state['mechanisms']['1200003']['remaining'], 1)

        # Floor 3 Col 1 (102): 2nd win -> 1200003 expires & revokes ONLY its +20/+20/+20, preserving 1310008 (+20 attr16, +30 attr17)!
        drv.enter_and_win_battle(102, step_gain=10)
        self.assertNotIn('1200003', drv.state['mechanisms'])
        self.assertEqual(drv.state['attrs'][15], base_15)
        self.assertEqual(drv.state['attrs'][16], base_16 + 20)
        self.assertEqual(drv.state['attrs'][17], base_17 + 30)
        self.assertEqual(drv.state['attrs'][1], 45)

        # Floor 3 Col 2 (201): Elite 4103201 (step_gain=10 -> 55)
        drv.enter_and_win_battle(201, step_gain=10)
        self.assertEqual(drv.state['attrs'][1], 55)

        # Floor 3 Col 3 (302): Surprise 40050 -> 400501 -> 40051..40056 (choose 4005x3 pool-400 tier-4 treasures!) -> 40057 -> 0 (finish_gain=10 -> 65)
        o_40050, _, f5a = rt.open_surprise_event(drv.state, 302)
        drv.preflight(f5a)
        drv.state = o_40050
        step_guard = 0
        while drv.state.get('pending') is not None:
            step_guard += 1
            self.assertLessEqual(step_guard, 12)
            p = drv.state['pending']
            opts = p['payload']['options']
            if not opts:
                drv.state, s_eff, fs = rt.choose_surprise_event(drv.state, p['revision'], 0, finish_gain=10, collection=drv.collection_set)
                drv.preflight(fs)
                drv._record_external_effect('f3_40050_close', s_eff)
                break
            pick = opts[-1]  # 400501 on root, 4005x3 on each stage
            intent = ev.build_event_intent(drv.state, pick, rng=drv.rng)
            drv.state, s_eff, fs = rt.choose_surprise_event(drv.state, p['revision'], pick, event_intent=intent, collection=drv.collection_set)
            drv.preflight(fs)
            drv._record_external_effect(f'f3_40050:{pick}', s_eff)
        self.assertEqual(drv.state['attrs'][1], 65)

        # Floor 3 Col 4 (401): Surprise 40060 -> 400603 -> 40065 -> 0 (finish_gain=10 -> 75)
        o_40060b, _, f6a = rt.open_surprise_event(drv.state, 401)
        drv.preflight(f6a)
        c_40060b, _, f6b = rt.choose_surprise_event(o_40060b, o_40060b['pending']['revision'], 400603)
        drv.preflight(f6b)
        d_40060b, _, f6c = rt.choose_surprise_event(c_40060b, c_40060b['pending']['revision'], 0, finish_gain=10)
        drv.preflight(f6c)
        drv.state = d_40060b
        self.assertEqual(drv.state['attrs'][1], 75)

        # Floor 3 Col 5 (502): Choice 20070 -> 200702 -> 0 (finish_gain=10 -> 85)
        drv.resolve_choice_event(502, [200702], finish_gain=10)
        self.assertEqual(drv.state['attrs'][1], 85)

        # Floor 3 Col 6 (603): Ending 60010 -> 600101 -> 60011 -> 0 (finish_gain=10 -> 95)
        o_end, _, fe1 = rt.open_ending_event(drv.state, 603, cross_run_context=_zero_cross_run_context())
        drv.preflight(fe1)
        c_end, _, fe2 = rt.choose_ending_event(o_end, o_end['pending']['revision'], 600101, cross_run_context=_zero_cross_run_context())
        drv.preflight(fe2)
        d_end, _, fe3 = rt.choose_ending_event(c_end, c_end['pending']['revision'], 0, finish_gain=10, cross_run_context=_zero_cross_run_context())
        drv.preflight(fe3)
        drv.state = d_end
        self.assertEqual(drv.state['attrs'][1], 95)

        # Floor 3 Col 7 (703): Final Boss 4103301 (step_gain=15 -> 95+15=110 >= 100 -> AUTO-WRAP without popup!)
        mech_before = drv.state['mech_total']
        won_f3, _ = drv.enter_and_win_battle(703)
        ended = rt.finish_default_final_boss(won_f3, 15, collection=drv.collection_set)
        drv.preflight(rt.final_boss_notifications(ended, before=won_f3))
        self.assertIsNone(ended['pending'])
        self.assertEqual(ended['phase'], 'ending_plot')
        self.assertEqual(ended['attrs'][1], 10)
        self.assertEqual(ended['mech_total'], mech_before + 15)
        drv.state = ended

        ready = rt.confirm_default_ending_plot(drv.state)
        drv.preflight(rt.ending_next_notifications(ready))
        drv.state = ready

        settled_meta, report, settle_eff = rt.prepare_default_settlement(
            drv.metadata, 1700012000, drv.collection_map, drv.new_collection, 1,
        )
        drv.preflight([(88307, report)])
        self.assertIsNone(settled_meta['active'])
        self.assertEqual(settle_eff['ending_id'], 1)
        self.assertGreater(len(drv.external_effects), 0)

    def test_missing_config_10090_preview_bindings_route_and_cold_replay(self):
        """The two explicit 10090 preview bindings acquire the real relic metadata and replay without RNG."""
        drv = NaturalRunDriver(self.codec, seed=303)
        drv.start({302: {'node_type': 7, 'param': 10010}})
        drv.enter_and_win_battle(102, step_gain=15)
        drv.enter_and_win_battle(201, step_gain=15)
        drv.resolve_choice_event(302, [100101], finish_gain=15)
        drv.resolve_choice_event(401, [100101], finish_gain=15)
        drv.resolve_choice_event(502, [100101], finish_gain=15)
        drv.visit_shop(603, step_gain=15, buy_indices=())
        drv.enter_and_win_battle(703, step_gain=15)
        drv.advance_to_next_floor(2, {})
        for nid in (102, 201, 302, 401, 502):
            if nid in (102, 201):
                drv.enter_and_win_battle(nid, step_gain=15)
            else:
                drv.resolve_choice_event(nid, [100402], finish_gain=15)
        drv.visit_shop(603, step_gain=15, buy_indices=())
        drv.enter_and_win_battle(703, step_gain=15)
        drv.advance_to_next_floor(3, {302: {'node_type': 7, 'param': 10090}})
        drv.enter_and_win_battle(102, step_gain=15)
        drv.enter_and_win_battle(201, step_gain=15)

        o_10090, _, f_op = rt.open_choice_event(drv.state, 302)
        drv.preflight(f_op)
        self.assertEqual(o_10090['pending']['payload'], {'event_id': 10090, 'options': [100901, 100902]})
        collection = frozenset(drv.collection_set)
        base_attrs = deepcopy(o_10090['attrs'])
        base_heroes = deepcopy(o_10090['heroes'])
        base_treasures = deepcopy(o_10090['treasures'])

        for opt_id, relic_id in ((100901, 1310023), (100902, 1310028)):
            revision = o_10090['pending']['revision']
            intent = ev.build_event_intent(o_10090, opt_id, rng=drv.rng)
            cold_input = _json_cold_roundtrip(o_10090)
            with patch('random.Random.randint', _forbid_rng), \
                 patch('random.Random.choice', _forbid_rng), \
                 patch('random.Random.sample', _forbid_rng), \
                 patch('random.Random.random', _forbid_rng):
                live, live_effect, live_frames = rt.choose_choice_event(
                    deepcopy(o_10090), revision, opt_id,
                    event_intent=intent, collection=collection,
                )
                cold, cold_effect, cold_frames = rt.choose_choice_event(
                    cold_input, revision, opt_id,
                    event_intent=intent, collection=collection,
                )
            self.assertEqual(live, cold)
            self.assertEqual(live_effect, cold_effect)
            self.assertEqual(live_frames, cold_frames)
            drv.preflight(live_frames)

            self.assertIn(relic_id, live['other_items'])
            self.assertIn(relic_id, live_effect['collection_adds'])
            operate_rows = next(body['update_list'] for msg_id, body in live_frames if msg_id == 88205)
            added_ids = {row['id'] for row in operate_rows if row.get('is_new') == 1}
            self.assertEqual(set(live_effect['collection_adds']), added_ids)
            item_effect_ids = {eff['id'] for eff in p301.ITEM_EFFECTS[relic_id]}
            state_effect_ids = {row['effect_id'] for row in live['effects']}
            self.assertTrue(item_effect_ids <= state_effect_ids)
            self.assertEqual(live['attrs'], base_attrs)
            self.assertEqual(live['heroes'], base_heroes)
            self.assertEqual(live['treasures'], base_treasures)
            self.assertEqual(live['pending']['kind'], 'event')
            self.assertEqual(live['pending']['payload']['event_id'], ev.effective_jump_event_id(opt_id))

            duplicate_snapshot = deepcopy(live)
            with patch('random.Random.randint', _forbid_rng), \
                 patch('random.Random.choice', _forbid_rng), \
                 patch('random.Random.sample', _forbid_rng), \
                 patch('random.Random.random', _forbid_rng):
                with self.assertRaises(ValueError):
                    rt.choose_choice_event(
                        live, revision, opt_id, event_intent=intent,
                        collection=collection,
                    )
            self.assertEqual(live, duplicate_snapshot)


if __name__ == '__main__':
    unittest.main()
