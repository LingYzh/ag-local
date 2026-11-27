"""Package B1 tests: configured battle/event-battle drops, tech 10399 (attrs[29]), lazy deferred queues, APC pools, and Codec preflight.

Note: BattleReport inputs used here are synthetic automation fixtures for server
reducer and protocol verification, not live client or battle-server captures.
"""

from copy import deepcopy
import hashlib
import os
from pathlib import Path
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
from tests.network import (
    test_h09_rogueteam_configured_run as cfg_t,
    test_h09_rogueteam_natural_run as nat_t,
)


FORMAL_LEGACY_ARCHIVE_11_TECH = (
    10101, 10102, 10103,
    10201, 10202, 10203,
    10399, 10401, 10403, 10501, 10503,
)

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
_SCHEMA_PATH = os.path.join(_REPO_ROOT, 'v5_server', 'artifacts', 'app307-resource321-static', 'schema.json')


def _forbid_rng():
    def _boom(*_args, **_kwargs):
        raise AssertionError('RNG must not be called inside configured reward reducers or frame renderers')

    return patch.multiple(
        random,
        Random=_boom,
        choice=_boom,
        sample=_boom,
        randint=_boom,
        randrange=_boom,
        random=_boom,
    )


def _decode_frames(codec, packets):
    decoded = []
    for command, body in packets:
        msg_name = f'p{command // 1000}_pb.sc_{command}'
        payload = codec.decode(msg_name, codec.encode(msg_name, body))
        decoded.append((command, msg_name, payload))
    return decoded


def _find_cmd(decoded, command):
    return [payload for cmd, _name, payload in decoded if cmd == command]


def _synthetic_hp_report(hero_ids, hp_by_id):
    return {
        'characters': [
            {'hero_id': hid, 'hp': hp_by_id[hid], 'max_hp': 10000}
            for hid in hero_ids
        ]
    }


def _sample_branch(rng, node_type):
    if node_type == 1:
        return 'program', 1
    if node_type == 2:
        # Outer 50% relic / 50% program tier >= 2 sampling.
        return ('relic', None) if rng.random() < 0.5 else ('program', 2)
    if node_type == 3:
        return 'program', 3
    raise ValueError(f'unexpected node_type={node_type}')


class _ConfiguredRewardDriver:
    """Zero-internal-RNG outer Tape/Random driver for configured runs."""

    def __init__(self, codec, *, seed=20261114, unlocked_tech=(), heroes=None, floor_overrides=None):
        self.codec = codec
        self.rng = random.Random(seed)
        self.seq = 1
        self.bid = 30000
        self.collection_set = frozenset()
        hero_rows = heroes or [
            {'hero_id': 1001, 'temp_id': 0, 'hp_ratio': 10000},
            {'hero_id': 1002, 'temp_id': 0, 'hp_ratio': 10000},
        ]
        meta = cfg_t._metadata(unlocked_tech)
        floor1 = cfg_t._default_floor(floor_overrides)
        self.metadata = rt.start_configured_run(
            meta,
            nat_t._SAVE_ID,
            hero_rows,
            nat_t._OWNED_HEROES,
            floor1,
            started_at=1700002000,
            difficulty=2,
            maximum_difficulty=2,
        )
        self.last_decoded = []
        self.preflight(rt.initialization_notifications(self.metadata))
        self.state = self.metadata['active']

    def preflight(self, packets):
        checked = rt.preflight_frames(self.codec, packets, self.seq)
        self.seq += len(checked)
        self.last_decoded = _decode_frames(self.codec, packets)
        return checked

    def sample_candidates(self, domain):
        candidates = list(domain['candidates'])
        count = min(int(domain['count']), len(candidates))
        if count <= 0:
            return []
        if len(candidates) == count:
            return candidates
        return sorted(self.rng.sample(candidates, count))

    def sample_relic_intent(self, iid):
        if iid in ed.POOL302_ID_SET:
            return None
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

    def open_nodes(self):
        return [n['node_id'] for n in self.state['nodes'] if n['state'] == 0]

    def fight_battle_until_win(
        self,
        node_id,
        *,
        branch=None,
        quality=None,
        lose_once=False,
        loss_report=None,
        win_report=None,
        team=None,
        step_gain=15,
        piggy_trigger=None,
        preferred_picks=None,
    ):
        assert node_id in self.open_nodes(), f'{node_id} not open: {self.open_nodes()}'
        with _forbid_rng():
            cur = rt.select_battle_node(self.state, node_id, piggy_trigger=piggy_trigger)

        if lose_once:
            self.bid += 1
            att = cur['next_attempt']
            with _forbid_rng():
                b_loss, loss_id = rt.prepare_battle(
                    cur, battle_type=78, destination=node_id, battle_times=1, bid=self.bid, attempt=att, team=team,
                )
                after_loss, _ev_loss, loss_frames = rt.apply_battle_result(b_loss, loss_id, 2, loss_report)
            self.preflight(loss_frames)
            assert after_loss['battle_passed_count'] == cur['battle_passed_count']
            assert after_loss['room_passed_count'] == cur['room_passed_count']
            cur = after_loss

        self.bid += 1
        att = cur['next_attempt']
        with _forbid_rng():
            bat_s, identity = rt.prepare_battle(
                cur, battle_type=78, destination=node_id, battle_times=1, bid=self.bid, attempt=att, team=team,
            )
            won_s, _evidence, win_frames = rt.apply_battle_result(bat_s, identity, 1, win_report)
        self.preflight(win_frames)
        self.state = won_s

        node = next(n for n in won_s['nodes'] if n['node_id'] == node_id)
        if rt._is_final_battle_node(node):
            return won_s, identity, []

        if branch is None:
            branch, default_q = _sample_branch(self.rng, node['node_type'])
            if quality is None:
                quality = default_q
        drop_intent = {'branch': branch} if branch == 'relic' else {'branch': branch, 'quality': quality}
        with _forbid_rng():
            primary_dom = rt.configured_primary_drop_domain(won_s, branch=branch, quality=quality)
        primary_choices = self.sample_candidates(primary_dom)

        deferred_head = None
        if not primary_choices:
            if node['node_type'] == 3:
                deferred_head = self.sample_candidates(
                    {'candidates': rt.configured_relic_candidates(won_s['other_items']), 'count': 3}
                )
            elif won_s['attrs'].get(29) == 1 and won_s['battle_passed_count'] <= 2:
                deferred_head = self.sample_candidates(
                    {'candidates': rt.configured_program_candidates(won_s['treasures']),
                     'count': won_s['attrs'].get(10, 3)}
                )

        with _forbid_rng():
            rewarded = rt.prepare_configured_battle_reward(
                won_s, drop_intent, primary_choices, step_gain, self.collection_set,
                deferred_head_choices=deferred_head,
            )
            reward_packets = rt.configured_battle_reward_notifications(won_s, rewarded)
        self.preflight(reward_packets)
        self.state = rewarded
        return self._drain_reward_queue(preferred_picks=preferred_picks, finish_gain=step_gain), identity, reward_packets

    def _pick_from_offers(self, candidates, window_idx, preferred_picks):
        offer_ids = list(candidates)
        if preferred_picks and window_idx in preferred_picks:
            pref = preferred_picks[window_idx]
            if callable(pref):
                chosen = pref(self.state, offer_ids)
                if chosen in offer_ids:
                    return chosen
            elif pref in offer_ids:
                return pref
        return offer_ids[0]

    def _drain_reward_queue(self, *, preferred_picks=None, finish_gain=15, mechanism_choices=None, preferred_mechanism=None):
        history = []
        win_idx = 0
        steps = 0
        while self.state.get('pending') is not None:
            steps += 1
            assert steps <= 20
            pend = self.state['pending']
            kind = pend['kind']
            if kind == 'reward':
                payload = pend['payload']
                offers = list(payload['candidates'])
                pick_id = self._pick_from_offers(offers, win_idx, preferred_picks)
                is_relic = payload['reward_type'] == 'relic'
                r_intent = self.sample_relic_intent(pick_id) if is_relic else None
                with _forbid_rng():
                    follow_dom = rt.configured_followup_reward_domain(
                        self.state, pend['revision'], pick_id, self.collection_set, relic_intent=r_intent,
                    )
                followup_choices = (
                    self.sample_candidates(follow_dom) if follow_dom['required'] else None
                )
                hits_thr = (
                    not follow_dom['required']
                    and not pend['queue']
                    and self.state['attrs'][1] + rt._effective_step_gain(self.state, payload.get('step_gain', finish_gain)) >= self.state['attrs'][20]
                )
                with _forbid_rng():
                    nxt, _eff, frames = rt.claim_configured_reward(
                        self.state, pend['revision'], pick_id, self.collection_set,
                        relic_intent=r_intent,
                        followup_choices=followup_choices,
                        mechanism_choices=(mechanism_choices or [1200001, 1200002, 1200003]) if hits_thr else None,
                    )
                self.preflight(frames)
                history.append({
                    'window_idx': win_idx,
                    'source': payload.get('source'),
                    'reward_type': payload['reward_type'],
                    'drop_type': payload['drop_type'],
                    'offers': list(offers),
                    'picked': pick_id,
                    'followup_domain': follow_dom,
                    'followup_choices': followup_choices,
                    'decoded': list(self.last_decoded),
                })
                self.state = nxt
                win_idx += 1
            elif kind == 'event':
                opts = pend['payload']['options']
                is_last = not pend['queue']
                if not opts:
                    with _forbid_rng():
                        nxt, _eff, frames = rt.choose_choice_event(
                            self.state, pend['revision'], 0,
                            finish_gain=finish_gain if is_last else None,
                            collection=self.collection_set,
                        )
                    self.preflight(frames)
                    self.state = nxt
                else:
                    opt_id = opts[0]
                    intent = ev.build_event_intent(self.state, opt_id, rng=self.rng)
                    closes_now = (
                        opt_id not in ed.EVENT_BATTLE_OPTIONS
                        and ev.effective_jump_event_id(opt_id) == 0
                        and is_last
                    )
                    with _forbid_rng():
                        nxt, _eff, frames = rt.choose_choice_event(
                            self.state, pend['revision'], opt_id,
                            event_intent=intent,
                            finish_gain=finish_gain if closes_now else None,
                            collection=self.collection_set,
                        )
                    self.preflight(frames)
                    self.state = nxt
            elif kind == 'mechanism':
                cands = pend['payload']['candidates']
                pick_m = preferred_mechanism if preferred_mechanism in cands else cands[0]
                with _forbid_rng():
                    nxt, _eff, frames = rt.claim_threshold_mechanism(
                        self.state, pend['revision'], pick_m, self.collection_set,
                    )
                self.preflight(frames)
                self.state = nxt
            else:
                raise AssertionError(f'unexpected pending kind={kind}')
        return history


class ConfiguredRewardsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = Path(_SCHEMA_PATH).read_bytes()
        cls.codec = Codec(raw, hashlib.sha256(raw).hexdigest())

    def test_10399_first_two_wins_get_two_windows_third_gets_one_and_legacy_11_tech_accepted(self):
        # Verify formal 11-tech archive starts cleanly with attrs[29] == 1 and attrs[13] == 4.
        # Floor 1 legal layout: 102 (Normal Col 1) -> 201 (Elite Col 2) -> 302 (Normal Col 3)
        drv = _ConfiguredRewardDriver(
            self.codec,
            seed=101,
            unlocked_tech=FORMAL_LEGACY_ARCHIVE_11_TECH,
            floor_overrides={302: {'node_type': 1, 'param': rt.FLOOR_ROOMS['1001']['params'][0]}},
        )
        self.assertEqual(drv.state['attrs'].get(29), 1)
        self.assertEqual(drv.state['attrs'].get(13), 4)
        self.assertEqual(drv.state['battle_passed_count'], 0)

        # Win #1 (Col 1 Normal) -> 2 windows (drop_type=1, then drop_type=2 from tech_10399)
        hist1, _id1, packets1 = drv.fight_battle_until_win(102, branch='program', quality=1)
        dec1 = _decode_frames(self.codec, packets1)
        sc88033_1 = _find_cmd(dec1, 88033)
        self.assertEqual(sc88033_1[0]['treasure_num'], 2)
        self.assertEqual(sc88033_1[0]['relic_num'], 0)
        self.assertEqual(drv.state['battle_passed_count'], 1)
        self.assertEqual(len(hist1), 2)
        self.assertEqual((hist1[0]['source'], hist1[0]['drop_type']), ('primary', 1))
        self.assertEqual((hist1[1]['source'], hist1[1]['drop_type']), ('tech_10399', 2))
        sc88015_follow = _find_cmd(hist1[0]['decoded'], 88015)
        self.assertEqual(sc88015_follow[-1]['other_info']['event_type'], 1)
        self.assertEqual(sc88015_follow[-1]['other_info']['drop_type'], 2)

        # Win #2 (Col 2 Elite, program tier>=2) -> 2 windows (drop_type=1, then drop_type=2 from tech_10399)
        hist2, _id2, packets2 = drv.fight_battle_until_win(201, branch='program', quality=2)
        dec2 = _decode_frames(self.codec, packets2)
        self.assertEqual(_find_cmd(dec2, 88033)[0]['treasure_num'], 2)
        self.assertEqual(drv.state['battle_passed_count'], 2)
        self.assertEqual(len(hist2), 2)
        self.assertEqual((hist2[0]['drop_type'], hist2[1]['drop_type']), (1, 2))

        # Win #3 (Col 3 Normal) -> 1 window ONLY (drop_type=1); 10399 budget (<= 2 victories) exhausted.
        hist3, _id3, packets3 = drv.fight_battle_until_win(302, branch='program', quality=1)
        dec3 = _decode_frames(self.codec, packets3)
        self.assertEqual(_find_cmd(dec3, 88033)[0]['treasure_num'], 1)
        self.assertEqual(drv.state['battle_passed_count'], 3)
        self.assertEqual(len(hist3), 1)
        self.assertEqual((hist3[0]['source'], hist3[0]['drop_type']), ('primary', 1))

        # Without 10399, even victory #1 gets 1 window only.
        drv_no_tech = _ConfiguredRewardDriver(self.codec, seed=102, unlocked_tech=())
        self.assertEqual(drv_no_tech.state['attrs'].get(29, 0), 0)
        hist_no, _idx, p_no = drv_no_tech.fight_battle_until_win(102, branch='program', quality=1)
        self.assertEqual(_find_cmd(_decode_frames(self.codec, p_no), 88033)[0]['treasure_num'], 1)
        self.assertEqual(len(hist_no), 1)

    def test_sequential_followup_domain_keeps_unpicked_excludes_owned_and_reflects_effects(self):
        tech = cfg_t._tech_closure((10399,))
        self.assertIn(10399, tech)
        drv = _ConfiguredRewardDriver(self.codec, seed=202, unlocked_tech=tech)
        drv.fight_battle_until_win(102, branch='program', quality=1)
        self.assertEqual(drv.state['battle_passed_count'], 1)

        # Col 2 (201) Elite Win #2 -> primary relic 1310006 + tech_10399 program
        cur = rt.select_battle_node(drv.state, 201)
        bat_s, identity = rt.prepare_battle(cur, battle_type=78, destination=201, battle_times=1, bid=9001, attempt=cur['next_attempt'])
        won_s, _evb, f_win = rt.apply_battle_result(bat_s, identity, 1, None)
        drv.preflight(f_win)
        self.assertEqual(won_s['battle_passed_count'], 2)

        with _forbid_rng():
            rel_dom = rt.configured_primary_drop_domain(won_s, branch='relic')
        self.assertEqual(len(rel_dom['candidates']), 61)
        other_relics = [r for r in rel_dom['candidates'] if r not in (1310006, 1310009, 1310008)]
        offers_w1 = [1310006, other_relics[0], other_relics[1]]
        with _forbid_rng():
            rew = rt.prepare_configured_battle_reward(
                won_s, {'branch': 'relic'}, offers_w1, 15, drv.collection_set,
            )
            rew_packets = rt.configured_battle_reward_notifications(won_s, rew)
        drv.preflight(rew_packets)

        # Pick 1310006 with deterministic relic_intent adding 2 bonus programs [p_bonus1, p_bonus2]
        prog_before = set(rt.configured_program_candidates(rew['treasures']))
        p_bonus = sorted(prog_before)[:2]
        r_intent = {'treasures': {'13100061': p_bonus}, 'upgrades': {}}

        with _forbid_rng():
            follow_dom = rt.configured_followup_reward_domain(
                rew, rew['pending']['revision'], 1310006, drv.collection_set, relic_intent=r_intent,
            )
        self.assertTrue(follow_dom['required'])
        self.assertEqual(follow_dom['source'], 'tech_10399')
        self.assertEqual(follow_dom['drop_type'], 2)
        for pb in p_bonus:
            self.assertNotIn(pb, follow_dom['candidates'])

        # Program -> Program keeps Window 1 unpicked offers in Window 2 domain and excludes picked item!
        drv2 = _ConfiguredRewardDriver(self.codec, seed=203, unlocked_tech=tech)
        hist1, _id1, _f1 = drv2.fight_battle_until_win(102, branch='program', quality=1)
        w1_offers = hist1[0]['offers']
        w1_picked = hist1[0]['picked']
        w1_unpicked = [x for x in w1_offers if x != w1_picked]
        w2_domain = hist1[0]['followup_domain']['candidates']
        self.assertNotIn(w1_picked, w2_domain)
        for u in w1_unpicked:
            self.assertIn(u, w2_domain)

        # Check relic 1310009 (+1 attrs[10]) vs 1310008 (-1 attrs[10]) live count reflection
        rew_mod = rt.prepare_configured_battle_reward(
            won_s, {'branch': 'relic'}, [1310009, 1310008, other_relics[2]], 15, drv.collection_set,
        )
        with _forbid_rng():
            d_plus = rt.configured_followup_reward_domain(
                rew_mod, rew_mod['pending']['revision'], 1310009, drv.collection_set,
            )
            d_minus = rt.configured_followup_reward_domain(
                rew_mod, rew_mod['pending']['revision'], 1310008, drv.collection_set,
            )
        self.assertEqual(d_plus['count'], rew_mod['attrs'][10] + 1)
        self.assertEqual(d_minus['count'], rew_mod['attrs'][10] - 1)

    def test_program_pool_exhaustion_clamps_without_fabricating_owned(self):
        tech = cfg_t._tech_closure((10399,))
        drv = _ConfiguredRewardDriver(self.codec, seed=303, unlocked_tech=tech)
        cur = rt.select_battle_node(drv.state, 102)
        bat_s, identity = rt.prepare_battle(cur, battle_type=78, destination=102, battle_times=1, bid=30301, attempt=1)
        won_s, _evb, f_win = rt.apply_battle_result(bat_s, identity, 1, None)
        drv.preflight(f_win)

        # Leave only 2 unowned programs before primary claim:
        # Window 1 offers those 2 (clamped 3 -> 2). Claiming 1 leaves 1 unowned -> Window 2 gets count=1!
        almost_all = list(rt.ALL_PROGRAM_IDS[:-2])
        won_2_left = deepcopy(won_s)
        won_2_left['treasures'] = [{'id': tid, 'rare': rt.treasure_default_rarity(tid)} for tid in almost_all]
        rt.sync_effects(won_2_left)

        with _forbid_rng():
            dom2 = rt.configured_primary_drop_domain(won_2_left, branch='program', quality=1)
        self.assertEqual(dom2['count'], 2)
        self.assertEqual(dom2['candidates'], list(rt.ALL_PROGRAM_IDS[-2:]))
        rew2 = rt.prepare_configured_battle_reward(
            won_2_left, {'branch': 'program', 'quality': 1}, dom2['candidates'], 15, drv.collection_set,
        )
        with _forbid_rng():
            f_dom = rt.configured_followup_reward_domain(
                rew2, rew2['pending']['revision'], dom2['candidates'][0], drv.collection_set,
            )
        self.assertEqual(f_dom, {
            'required': True,
            'reward_type': 'program',
            'drop_type': 2,
            'source': 'tech_10399',
            'candidates': [rt.ALL_PROGRAM_IDS[-1]],
            'count': 1,
        })
        nxt2, _e2, fr2 = rt.claim_configured_reward(
            rew2, rew2['pending']['revision'], dom2['candidates'][0], drv.collection_set,
            followup_choices=[rt.ALL_PROGRAM_IDS[-1]],
        )
        rt.preflight_frames(self.codec, fr2, 1)
        self.assertEqual(nxt2['pending']['kind'], 'reward')
        self.assertEqual(
            nxt2['pending']['payload']['candidates'],
            [rt.ALL_PROGRAM_IDS[-1]],
        )

        # Leave only 1 unowned program: claiming it leaves 0 unowned -> tech_10399 auto-skips cleanly!
        won_1_left = deepcopy(won_s)
        won_1_left['treasures'] = [{'id': tid, 'rare': rt.treasure_default_rarity(tid)} for tid in rt.ALL_PROGRAM_IDS[:-1]]
        rt.sync_effects(won_1_left)
        dom1 = rt.configured_primary_drop_domain(won_1_left, branch='program', quality=1)
        self.assertEqual(dom1['count'], 1)
        rew1 = rt.prepare_configured_battle_reward(
            won_1_left, {'branch': 'program', 'quality': 1}, dom1['candidates'], 15, drv.collection_set,
        )
        f_dom0 = rt.configured_followup_reward_domain(
            rew1, rew1['pending']['revision'], dom1['candidates'][0], drv.collection_set,
        )
        self.assertFalse(f_dom0['required'])
        done1, _e1, fr1 = rt.claim_configured_reward(
            rew1, rew1['pending']['revision'], dom1['candidates'][0], drv.collection_set,
        )
        rt.preflight_frames(self.codec, fr1, 1)
        self.assertIsNone(done1['pending'])
        self.assertEqual(done1['room_passed_count'], 1)

    def test_apc_61_relic_domain_pool302_and_sequential_two_relic_windows(self):
        # Verify exact 61 APC relics = 55 POOL301 + 6 POOL302, excl. 133xxxx.
        self.assertEqual(len(rt.APC_RELIC_IDS), 61)
        self.assertEqual(rt.APC_RELIC_ID_SET, p301.POOL301_ID_SET | ed.POOL302_ID_SET)
        for rid in rt.APC_RELIC_IDS:
            self.assertFalse(1330000 <= rid < 1340000)

        tech = cfg_t._tech_closure((10399,))
        # Continuous legal Floor 1 path:
        #   102 (Col 1 Normal) -> 201 (Col 2 Elite: pick 1310017!) -> 302 (Col 3 Elite: two relic windows!) -> 401 (Col 4 Normal with hp_report)
        drv = _ConfiguredRewardDriver(
            self.codec,
            seed=405,
            unlocked_tech=tech,
            heroes=[
                {'hero_id': 1001, 'temp_id': 0, 'hp_ratio': 5000},
                {'hero_id': 1002, 'temp_id': 0, 'hp_ratio': 5000},
            ],
            floor_overrides={
                302: {'node_type': 2, 'param': rt.FLOOR_ROOMS['2001']['params'][0]},
                401: {'node_type': 1, 'param': rt.FLOOR_ROOMS['1001']['params'][0]},
                502: {'node_type': 1, 'param': rt.FLOOR_ROOMS['1001']['params'][0]},
            },
        )
        drv.fight_battle_until_win(102, branch='program', quality=1)
        self.assertEqual(drv.state['battle_passed_count'], 1)

        # Win #2 (Col 2 Elite 201): primary=relic, offer includes 1310017 and pick it cleanly!
        cur2 = rt.select_battle_node(drv.state, 201)
        bat2, id2 = rt.prepare_battle(cur2, battle_type=78, destination=201, battle_times=1, bid=40502, attempt=cur2['next_attempt'])
        won2, _e2, f2 = rt.apply_battle_result(bat2, id2, 1, None)
        drv.preflight(f2)
        dom2 = rt.configured_primary_drop_domain(won2, branch='relic')
        self.assertIn(1310017, dom2['candidates'])
        self.assertIn(1320004, dom2['candidates'])
        rew2 = rt.prepare_configured_battle_reward(
            won2, {'branch': 'relic'}, [1310017, 1320004, 1320001], 15, drv.collection_set,
        )
        drv.preflight(rt.configured_battle_reward_notifications(won2, rew2))
        drv.state = rew2
        drv._drain_reward_queue(preferred_picks={0: 1310017})
        self.assertTrue(p301.has_active_relic(drv.state, 1310017))
        self.assertEqual(drv.state['battle_passed_count'], 2)

        # Also check 3-window case (primary relic + relic_1310017 + tech_10399) while battle_passed_count <= 2!
        # Snapshot 201 with 1310017 already active and battle_passed_count == 1 -> win gives 3 windows!
        s_triple = deepcopy(drv.state)
        # Re-open 302 while battle_passed_count == 1 to verify 3-window 88033 count (relic_num=2, treasure_num=1)
        s_triple['battle_passed_count'] = 1
        cur3_triple = rt.select_battle_node(s_triple, 302)
        b3t, i3t = rt.prepare_battle(cur3_triple, battle_type=78, destination=302, battle_times=1, bid=40509, attempt=cur3_triple['next_attempt'])
        w3t, _et, fw3t = rt.apply_battle_result(b3t, i3t, 1, None)
        self.assertEqual(w3t['battle_passed_count'], 2)
        d3t = rt.configured_primary_drop_domain(w3t, branch='relic')
        r3t = rt.prepare_configured_battle_reward(w3t, {'branch': 'relic'}, d3t['candidates'][:3], 15, drv.collection_set)
        sc88033_3w = _find_cmd(_decode_frames(self.codec, rt.configured_battle_reward_notifications(w3t, r3t)), 88033)[0]
        self.assertEqual((sc88033_3w['relic_num'], sc88033_3w['treasure_num']), (2, 1))

        # Back on real un-reset drv (battle_passed_count == 2 -> 3): Win #3 Col 3 Elite 302!
        # Two sequential relic windows: Window 0 (primary relic) offers [1320004, r_keep_0, r_keep_1].
        # Pick 1320004 (POOL302 negative heal -300). Window 1 (relic_1310017) MUST keep r_keep_0/1 and exclude 1320004!
        cur3 = rt.select_battle_node(drv.state, 302)
        bat3, id3 = rt.prepare_battle(cur3, battle_type=78, destination=302, battle_times=1, bid=40503, attempt=cur3['next_attempt'])
        won3, _e3, f3 = rt.apply_battle_result(bat3, id3, 1, None)
        drv.preflight(f3)

        dom3 = rt.configured_primary_drop_domain(won3, branch='relic')
        self.assertNotIn(1310017, dom3['candidates'])
        self.assertIn(1320004, dom3['candidates'])
        r_keep = [r for r in dom3['candidates'] if r != 1320004][:2]
        rew3 = rt.prepare_configured_battle_reward(
            won3, {'branch': 'relic'}, [1320004, r_keep[0], r_keep[1]], 15, drv.collection_set,
        )
        r_packets3 = rt.configured_battle_reward_notifications(won3, rew3)
        drv.preflight(r_packets3)
        sc88033_3 = _find_cmd(_decode_frames(self.codec, r_packets3), 88033)[0]
        self.assertEqual((sc88033_3['relic_num'], sc88033_3['treasure_num']), (2, 0))

        # Check initialization_notifications mid-relic reward with POOL302 head!
        init_mid = rt.initialization_notifications({'active': rew3})
        rt.preflight_frames(self.codec, init_mid, 1)
        init_88015 = _find_cmd(_decode_frames(self.codec, init_mid), 88015)[0]
        self.assertEqual(init_88015['other_info']['event_type'], 2)
        self.assertEqual(init_88015['other_info']['drop_type'], 1)
        for opt in init_88015['other_info']['param_list']:
            self.assertEqual(opt['rare'], rules.ITEMS[str(opt['param'])]['sub_type'])

        with _forbid_rng():
            rel_follow = rt.configured_followup_reward_domain(
                rew3, rew3['pending']['revision'], 1320004, drv.collection_set,
            )
        self.assertEqual(rel_follow['source'], 'relic_1310017')
        self.assertEqual(rel_follow['reward_type'], 'relic')
        self.assertEqual(rel_follow['drop_type'], 1)
        self.assertNotIn(1320004, rel_follow['candidates'])
        self.assertNotIn(1310017, rel_follow['candidates'])
        for rk in r_keep:
            self.assertIn(rk, rel_follow['candidates'])

        rel_choices_w2 = sorted(rel_follow['candidates'][:rel_follow['count']])
        after_w0, _ew0, fw0 = rt.claim_configured_reward(
            rew3, rew3['pending']['revision'], 1320004, drv.collection_set, followup_choices=rel_choices_w2,
        )
        drv.preflight(fw0)
        self.assertIn(1320004, after_w0['other_items'])
        # With tech 10102 (attrs[18]==20), POOL302 13200041 ([1, 18, 1, -300]) applies -300 permille: 20 - 6 == 14.
        self.assertEqual(after_w0['attrs'][18], 14)
        # Tech source_type=1 effects remain intact after POOL302 + _sync_effects!
        self.assertTrue(any(e['source_type'] == 1 and e['source_id'] == 10399 for e in after_w0['effects']))

        drv.state = after_w0
        hist_rem = drv._drain_reward_queue()
        self.assertEqual(len(hist_rem), 1)
        self.assertEqual((hist_rem[0]['source'], hist_rem[0]['reward_type'], hist_rem[0]['drop_type']), ('relic_1310017', 'relic', 1))

        # Col 4 (401) Normal battle with synthetic HP report applies reduced 14 permille heal cleanly (+140 hp_ratio).
        rep4 = _synthetic_hp_report([1001, 1002], {1001: 4200, 1002: 4500})
        drv.fight_battle_until_win(401, branch='program', quality=1, win_report=rep4)
        self.assertEqual({h['hero_id']: h['hp_ratio'] for h in drv.state['heroes']}, {1001: 4340, 1002: 4640})

        # Also verify negative heal_permille (attrs[18] < 0) with 1320004 & has_hp_report=True returns 0 heal without crashing.
        neg_s = deepcopy(drv.state)
        neg_s['attrs'][18] = -50
        cur5 = rt.select_battle_node(neg_s, 502)
        b5, i5 = rt.prepare_battle(cur5, battle_type=78, destination=502, battle_times=1, bid=40599, attempt=cur5['next_attempt'])
        w5, _e5, fw5 = rt.apply_battle_result(b5, i5, 1, _synthetic_hp_report([1001, 1002], {1001: 3000, 1002: 3500}))
        rt.preflight_frames(self.codec, fw5, 1)
        d5 = rt.configured_primary_drop_domain(w5, branch='program', quality=1)
        r5 = rt.prepare_configured_battle_reward(w5, {'branch': 'program', 'quality': 1}, d5['candidates'][:3], 15, drv.collection_set)
        self.assertEqual({h['hero_id']: h['hp_ratio'] for h in r5['heroes']}, {1001: 3000, 1002: 3500})

    def test_elite_branches_and_boss_tier3_plus_deferred_relic(self):
        tech = cfg_t._tech_closure((10399,))
        # Natural Floor 1 path to Col 7 Boss:
        # 102 (Normal Col 1) -> 201 (Elite Col 2) -> 302 (Rest/Event Col 3) -> 401 (Event Col 4) -> 502 (Event Col 5) -> 603 (Rest Col 6) -> 703 (Boss Col 7)
        ev_id = rt.FLOOR_ROOMS['7001']['params'][0]
        rest_id = rt.FLOOR_ROOMS['6001']['params'][0]
        drv = _ConfiguredRewardDriver(
            self.codec,
            seed=505,
            unlocked_tech=tech,
            floor_overrides={
                302: {'node_type': 6, 'param': rest_id},
                401: {'node_type': 7, 'param': 10040},
                502: {'node_type': 6, 'param': rest_id},
                603: {'node_type': 6, 'param': rest_id},
            },
        )
        # Col 1 Normal (Win #1)
        drv.fight_battle_until_win(102, branch='program', quality=1)

        # Col 2 Elite (Win #2): program branch enforces min_tier >= 2
        cur_e = rt.select_battle_node(drv.state, 201)
        bat_e, id_e = rt.prepare_battle(cur_e, battle_type=78, destination=201, battle_times=1, bid=50502, attempt=cur_e['next_attempt'])
        won_e, _ee, fe = rt.apply_battle_result(bat_e, id_e, 1, None)
        drv.preflight(fe)

        with self.assertRaises(ValueError):
            rt.configured_primary_drop_domain(won_e, branch='program', quality=1)
        dom_e2 = rt.configured_primary_drop_domain(won_e, branch='program', quality=2)
        self.assertTrue(all(rules.ITEMS[str(x)]['sub_type'] >= 2 for x in dom_e2['candidates']))
        rew_e = rt.prepare_configured_battle_reward(
            won_e, {'branch': 'program', 'quality': 2}, dom_e2['candidates'][:3], 15, drv.collection_set,
        )
        drv.preflight(rt.configured_battle_reward_notifications(won_e, rew_e))
        drv.state = rew_e
        drv._drain_reward_queue()

        # Pass Col 3..Col 6 rest/event nodes (no extra combat) to reach Col 7 Boss (703)
        for nid in (302, 401, 502, 603):
            if nid == 401:
                opened, _oe, fo = rt.open_choice_event(drv.state, 401)
                drv.preflight(fo)
                drv.state = opened
                drv._drain_reward_queue()
            else:
                opened, _re, fo = rt.open_rest_event(drv.state, nid)
                drv.preflight(fo)
                drv.state = opened
                while drv.state.get('pending') is not None:
                    pend = drv.state['pending']
                    if pend['kind'] == 'mechanism':
                        pick_m = pend['payload']['candidates'][0]
                        nxt, _me, fm = rt.claim_threshold_mechanism(drv.state, pend['revision'], pick_m, drv.collection_set)
                        drv.preflight(fm)
                        drv.state = nxt
                        continue
                    opts = pend['payload']['options']
                    cur_eid = pend['payload']['event_id']
                    if cur_eid == 50010:
                        opt_id = 500102
                        nxt, _ec, fc = rt.choose_rest_event(
                            drv.state, pend['revision'], opt_id,
                            follow_event_id=50011,
                            collection=drv.collection_set,
                        )
                    else:
                        opt_id = opts[-1] if opts else 0
                        intent = ev.build_event_intent(drv.state, opt_id, rng=drv.rng) if opt_id else None
                        closes_now = (cur_eid == 50012 and not pend['queue']) or (
                            cur_eid not in (50010, 50011, 50013)
                            and ev.effective_jump_event_id(opt_id) == 0
                            and not pend['queue']
                        )
                        hits_thr = closes_now and drv.state['attrs'][1] + 15 >= drv.state['attrs'][20]
                        nxt, _ec, fc = rt.choose_rest_event(
                            drv.state, pend['revision'], opt_id,
                            event_intent=intent,
                            finish_gain=15 if closes_now else None,
                            mechanism_choices=[1200001, 1200002, 1200003] if hits_thr else None,
                            collection=drv.collection_set,
                        )
                    drv.preflight(fc)
                    drv.state = nxt

        # Col 7 Boss (Win #3): primary tier >= 3 ONLY + deferred boss_relic (drop_type=1)
        cur_b = rt.select_battle_node(drv.state, 703)
        bat_b, id_b = rt.prepare_battle(cur_b, battle_type=78, destination=703, battle_times=1, bid=50503, attempt=cur_b['next_attempt'])
        won_b, _eb, fb = rt.apply_battle_result(bat_b, id_b, 1, None)
        drv.preflight(fb)

        for bad_q in (1, 2):
            with self.assertRaises(ValueError):
                rt.configured_primary_drop_domain(won_b, branch='program', quality=bad_q)
        with self.assertRaises(ValueError):
            rt.configured_primary_drop_domain(won_b, branch='relic')

        dom_b3 = rt.configured_primary_drop_domain(won_b, branch='program', quality=3)
        self.assertTrue(all(rules.ITEMS[str(x)]['sub_type'] >= 3 for x in dom_b3['candidates']))

        # Case A (battle_passed_count == 3): 2 windows (primary tier>=3 program + boss_relic)
        rew_b = rt.prepare_configured_battle_reward(
            won_b, {'branch': 'program', 'quality': 3}, dom_b3['candidates'][:3], 15, drv.collection_set,
        )
        rb_packets = rt.configured_battle_reward_notifications(won_b, rew_b)
        drv.preflight(rb_packets)
        sc88033_b = _find_cmd(_decode_frames(self.codec, rb_packets), 88033)[0]
        self.assertEqual((sc88033_b['treasure_num'], sc88033_b['relic_num']), (1, 1))
        # Verify outer 50/50 Elite branch sampler hits both 'relic' and 'program' across seeds
        sampled_branches = {_sample_branch(random.Random(seed), 2)[0] for seed in range(20)}
        self.assertEqual(sampled_branches, {'relic', 'program'})

        drv.state = rew_b
        hist_b = drv._drain_reward_queue()
        self.assertEqual(
            [(h['source'], h['reward_type'], h['drop_type']) for h in hist_b],
            [('primary', 'treasure', 1), ('boss_relic', 'relic', 1)],
        )

        # Case B (Boss when battle_passed_count == 2 <= 2): also appends tech_10399 -> (2, 1) windows!
        won_b_2 = deepcopy(won_b)
        won_b_2['battle_passed_count'] = 2
        rew_b2 = rt.prepare_configured_battle_reward(
            won_b_2, {'branch': 'program', 'quality': 3}, dom_b3['candidates'][:3], 15, drv.collection_set,
        )
        sc88033_b2 = _find_cmd(_decode_frames(self.codec, rt.configured_battle_reward_notifications(won_b_2, rew_b2)), 88033)[0]
        self.assertEqual((sc88033_b2['treasure_num'], sc88033_b2['relic_num']), (2, 1))
        self.assertEqual(
            [q['payload']['source'] for q in rew_b2['pending']['queue']],
            ['boss_relic', 'tech_10399'],
        )

    def test_real_event_battle_30070_counts_losses_retries_duplicates_and_trailing_event(self):
        tech = cfg_t._tech_closure((10399,))
        drv = _ConfiguredRewardDriver(
            self.codec,
            seed=606,
            unlocked_tech=tech,
            floor_overrides={302: {'node_type': 7, 'param': 30070}},
        )
        # Walk Col 1 (102) & Col 2 (201) cleanly to reach Col 3 event 302
        drv.fight_battle_until_win(102, branch='program', quality=1)
        drv.fight_battle_until_win(201, branch='program', quality=2)
        self.assertEqual(drv.state['battle_passed_count'], 2)

        # Reset battle_passed_count == 0 on a snapshot right before opening Col 3 event 30070
        # so we also verify 10399 drop_type=2 extra window + trailing event queue on event-battle win!
        # (B1 has no 10699 skip-battle yet; natural Col 1+2 increment count to 2 before Col 3.)
        s_under_cap = deepcopy(drv.state)
        s_under_cap['battle_passed_count'] = 0

        # Part 1: On real count==2 -> event battle becomes #3 (loss +0, retry win +1 == 3, dup raises, no extra 10399)
        opened_3, _oe3, fo3 = rt.open_choice_event(drv.state, 302)
        drv.preflight(fo3)
        opt_3, _e3, fopt3 = rt.choose_choice_event(opened_3, opened_3['pending']['revision'], 300701, collection=drv.collection_set)
        drv.preflight(fopt3)
        b_loss3, id_l3 = rt.prepare_battle(opt_3, battle_type=78, destination=302, battle_times=1, bid=60601, attempt=opt_3['next_attempt'])
        after_l3, _el3, fl3 = rt.apply_battle_result(b_loss3, id_l3, 2, None)
        drv.preflight(fl3)
        self.assertEqual(after_l3['battle_passed_count'], 2)

        b_win3, id_w3 = rt.prepare_battle(after_l3, battle_type=78, destination=302, battle_times=1, bid=60602, attempt=after_l3['next_attempt'])
        won_3, _ew3, fw3 = rt.apply_battle_result(b_win3, id_w3, 1, None)
        drv.preflight(fw3)
        self.assertEqual(won_3['battle_passed_count'], 3)

        snap = deepcopy(won_3)
        with self.assertRaises(ValueError):
            rt.apply_battle_result(won_3, id_w3, 1, None)
        self.assertEqual(won_3, snap)

        dom_3 = rt.configured_event_battle_drop_domain(won_3)
        self.assertEqual((dom_3['source'], dom_3['drop_type']), ('event_program', 1))
        res_3, _re3, fr3 = rt.resolve_configured_event_battle(
            won_3, choices=drv.sample_candidates(dom_3), collection=drv.collection_set, finish_gain=15,
        )
        drv.preflight(fr3)
        self.assertEqual(res_3['pending']['queue'], [])  # count == 3 -> NO 10399 extra!
        drv.state = res_3
        drv._drain_reward_queue()
        self.assertEqual(drv.state['battle_passed_count'], 3)  # _finish_room_basic MUST NOT double-count!

        # Part 2: Event-battle with count <= 2 (0 -> 1) + genuine 1200002 trailing event queue!
        # Grant 1200002 cleanly via threshold on an under-cap run before entering 302 (param=30070, extra_event=10040)
        d_m = _ConfiguredRewardDriver(self.codec, seed=608, unlocked_tech=tech, floor_overrides={302: {'node_type': 7, 'param': 30070}})
        d_m.state['attrs'][1] = d_m.state['attrs'][20] - 5
        d_m.fight_battle_until_win(102, branch='program', quality=1)  # crosses threshold on 102 finish!
        # wait: fight_battle_until_win claims first mechanism (1200001); reset on 201 with preferred_mechanism=1200002 cleanly:
        d_ev = _ConfiguredRewardDriver(self.codec, seed=609, unlocked_tech=tech, floor_overrides={302: {'node_type': 7, 'param': 30070}})
        d_ev.state['attrs'][1] = d_ev.state['attrs'][20] - 5
        c_1 = rt.select_battle_node(d_ev.state, 102)
        b_1, i_1 = rt.prepare_battle(c_1, battle_type=78, destination=102, battle_times=1, bid=60901, attempt=c_1['next_attempt'])
        w_1, _, fw_1 = rt.apply_battle_result(b_1, i_1, 1, None)
        d_ev.preflight(fw_1)
        dm1 = rt.configured_primary_drop_domain(w_1, branch='program', quality=1)
        rw1 = rt.prepare_configured_battle_reward(w_1, {'branch': 'program', 'quality': 1}, dm1['candidates'][:3], 15, d_ev.collection_set)
        d_ev.preflight(rt.configured_battle_reward_notifications(w_1, rw1))
        d_ev.state = rw1
        d_ev._drain_reward_queue(preferred_mechanism=1200002)
        c_2 = rt.select_battle_node(d_ev.state, 201)
        b_2, i_2 = rt.prepare_battle(c_2, battle_type=78, destination=201, battle_times=1, bid=60902, attempt=c_2['next_attempt'])
        w_2, _, fw_2 = rt.apply_battle_result(b_2, i_2, 1, None)
        d_ev.preflight(fw_2)
        dm2 = rt.configured_primary_drop_domain(w_2, branch='program', quality=2)
        rw2 = rt.prepare_configured_battle_reward(w_2, {'branch': 'program', 'quality': 2}, dm2['candidates'][:3], 15, d_ev.collection_set)
        d_ev.preflight(rt.configured_battle_reward_notifications(w_2, rw2))
        d_ev.state = rw2
        d_ev._drain_reward_queue()
        s_under_cap = deepcopy(d_ev.state)
        s_under_cap['battle_passed_count'] = 0  # (B1 has no 10699 battle-skip yet; Col 1+2 incremented count to 2 before Col 3)
        self.assertIn('1200002', s_under_cap['mechanisms'])

        opened_1, _oe1, fo1 = rt.open_choice_event(s_under_cap, 302, extra_event=10040)
        rt.preflight_frames(self.codec, fo1, 1)
        opt_1, _e1, fopt1 = rt.choose_choice_event(opened_1, opened_1['pending']['revision'], 300701, collection=drv.collection_set)
        rt.preflight_frames(self.codec, fopt1, 1)
        bw1, idw1 = rt.prepare_battle(opt_1, battle_type=78, destination=302, battle_times=1, bid=60603, attempt=opt_1['next_attempt'])
        won_1, _ew1, fw1 = rt.apply_battle_result(bw1, idw1, 1, None)
        rt.preflight_frames(self.codec, fw1, 1)
        self.assertEqual(won_1['battle_passed_count'], 1)
        dom_1 = rt.configured_event_battle_drop_domain(won_1)
        res_1, _re1, fr1 = rt.resolve_configured_event_battle(
            won_1, choices=d_ev.sample_candidates(dom_1), collection=drv.collection_set,
        )
        rt.preflight_frames(self.codec, fr1, 1)
        self.assertEqual(res_1['pending']['payload']['source'], 'event_program')
        self.assertEqual(res_1['pending']['queue'][0]['kind'], 'deferred_reward')
        self.assertEqual(res_1['pending']['queue'][0]['payload']['source'], 'tech_10399')
        self.assertEqual(res_1['pending']['queue'][1]['kind'], 'event')
        self.assertEqual(res_1['pending']['queue'][1]['payload']['event_id'], 10040)
        self.assertEqual(res_1['room_passed_count'], s_under_cap['room_passed_count'])

        # Drain: event_program (room unfinished) -> tech_10399 (promotes 10040, room STILL unfinished) -> 10040 (finishes room!)
        d_ev.state = res_1
        c_p1 = res_1['pending']['payload']['candidates'][0]
        f_dom_ev = rt.configured_followup_reward_domain(res_1, res_1['pending']['revision'], c_p1, d_ev.collection_set)
        after_ep, _, f_ep = rt.claim_configured_reward(
            res_1, res_1['pending']['revision'], c_p1, d_ev.collection_set, followup_choices=d_ev.sample_candidates(f_dom_ev),
        )
        rt.preflight_frames(self.codec, f_ep, 1)
        self.assertEqual(after_ep['pending']['kind'], 'reward')
        self.assertEqual(after_ep['pending']['payload']['source'], 'tech_10399')
        self.assertEqual(after_ep['room_passed_count'], s_under_cap['room_passed_count'])

        c_p2 = after_ep['pending']['payload']['candidates'][0]
        after_t2, _, f_t2 = rt.claim_configured_reward(after_ep, after_ep['pending']['revision'], c_p2, d_ev.collection_set)
        rt.preflight_frames(self.codec, f_t2, 1)
        self.assertEqual(after_t2['pending']['kind'], 'event')
        self.assertEqual(after_t2['pending']['payload']['event_id'], 10040)
        self.assertEqual(after_t2['room_passed_count'], s_under_cap['room_passed_count'])  # trailing event keeps room open!

        d_ev.state = after_t2
        d_ev._drain_reward_queue()
        self.assertIsNone(d_ev.state['pending'])
        self.assertEqual(d_ev.state['battle_passed_count'], 1)
        self.assertEqual(d_ev.state['room_passed_count'], s_under_cap['room_passed_count'] + 1)

    def test_final_boss_4103301_4103304_zero_drops_zero_gold_no_10399_pseudo_window(self):
        tech = cfg_t._tech_closure((10399,))
        drv_f1 = _ConfiguredRewardDriver(self.codec, seed=709, unlocked_tech=tech)
        for ending_id, final_param in rt._STORY_ENDING_STAGES.items():
            s3 = deepcopy(drv_f1.state)
            s3['floor'] = 3
            s3['nodes'] = rt.floor_intent(3, nat_t._build_floor_choices(3, overrides={}))['nodes']
            s3['ending_id'] = ending_id
            s3['battle_passed_count'] = 1  # Strictly <= 2 even after final battle win (1 -> 2)!
            for n in s3['nodes']:
                if n['node_id'] == 703:
                    n['node_type'] = 4
                    n['state'] = 0
                    n['param'] = final_param
                elif n['node_id'] == 603:
                    n['state'] = 3
                    n['next_id_list'] = [703]
                else:
                    n['state'] = 2
            s3['node_id'] = 0
            cur_f = rt.select_battle_node(s3, 703)
            bf, idf = rt.prepare_battle(cur_f, battle_type=78, destination=703, battle_times=1, bid=70900 + final_param % 10, attempt=cur_f['next_attempt'])
            won_f, _ef, f_wf = rt.apply_battle_result(bf, idf, 1, None)
            rt.preflight_frames(self.codec, f_wf, 1)
            self.assertEqual(won_f['battle_passed_count'], 2)

            with self.assertRaises(ValueError):
                rt.configured_primary_drop_domain(won_f, branch='program', quality=1)
            with self.assertRaises(ValueError):
                rt.prepare_configured_battle_reward(won_f, {'branch': 'program', 'quality': 1}, [rt.ALL_PROGRAM_IDS[0]], 15)

            gold_before = won_f['attrs'][6]
            done_f = rt.finish_configured_final_boss(won_f, 15, collection=drv_f1.collection_set)
            final_packets = rt.final_boss_notifications(done_f, before=won_f)
            rt.preflight_frames(self.codec, final_packets, 1)
            self.assertEqual(done_f['attrs'][6], gold_before)  # Zero gold!
            self.assertIsNone(done_f['pending'])
            self.assertEqual(len(done_f['treasures']), 0)
            self.assertEqual(len(done_f['other_items']), 0)
            dec_final = _decode_frames(self.codec, final_packets)
            self.assertEqual(
                _find_cmd(dec_final, 88033),
                [{'treasure_num': 0, 'relic_num': 0, 'coin_num': 0}],
            )  # Zero drops, zero coins, no pseudo 10399 window!

    def test_passive_effects_once_selected_team_hp_1200003_and_room_finish_after_queue(self):
        tech = cfg_t._tech_closure((10399,))
        heroes = [{'hero_id': hid, 'temp_id': 0, 'hp_ratio': 10000} for hid in (1001, 1002, 1003)]
        drv = _ConfiguredRewardDriver(
            self.codec, seed=808, unlocked_tech=tech, heroes=heroes,
            floor_overrides={302: {'node_type': 1, 'param': rt.FLOOR_ROOMS['1001']['params'][0]}},
        )
        selected_team = [{'hero_id': 1001, 'temp_id': 0}, {'hero_id': 1002, 'temp_id': 0}]  # 1003 stays on bench!
        selected_ids = [1001, 1002]

        # Win #1 (102): bring attrs[1] near attrs[20] so finishing 102 triggers mechanism threshold and grants real 1200003!
        drv.state['attrs'][1] = drv.state['attrs'][20] - 5
        cur1 = rt.select_battle_node(drv.state, 102)
        bat1, id1 = rt.prepare_battle(cur1, battle_type=78, destination=102, battle_times=1, bid=80800, attempt=1)
        won1, _e1, f1 = rt.apply_battle_result(bat1, id1, 1, None)
        drv.preflight(f1)
        dom1 = rt.configured_primary_drop_domain(won1, branch='program', quality=1)
        rew1 = rt.prepare_configured_battle_reward(won1, {'branch': 'program', 'quality': 1}, dom1['candidates'][:3], 15, drv.collection_set)
        drv.preflight(rt.configured_battle_reward_notifications(won1, rew1))
        drv.state = rew1
        drv._drain_reward_queue(preferred_mechanism=1200003)
        self.assertIn('1200003', drv.state['mechanisms'])
        self.assertEqual(drv.state['battle_passed_count'], 1)

        # Before Win #2 (201, battle_passed_count becomes 2 <= 2): acquire 1310015, 1310010, & 1310022 cleanly via p301
        s = deepcopy(drv.state)
        p301.apply_relic_acquisition(s, 1310015, drv.collection_set)
        p301.apply_relic_acquisition(s, 1310010, drv.collection_set)
        p301.apply_relic_acquisition(s, 1310022, drv.collection_set)
        drv.state = s

        cur = rt.select_battle_node(drv.state, 201)
        bat, ident = rt.prepare_battle(cur, battle_type=78, destination=201, battle_times=1, bid=80801, attempt=cur['next_attempt'], team=selected_team)
        rep = _synthetic_hp_report(selected_ids, {1001: 4000, 1002: 5000})
        won, _ev, f_win = rt.apply_battle_result(bat, ident, 1, rep)
        drv.preflight(f_win)

        dom = rt.configured_primary_drop_domain(won, branch='program', quality=2)
        rew = rt.prepare_configured_battle_reward(
            won, {'branch': 'program', 'quality': 2}, dom['candidates'][:3], 15, drv.collection_set,
        )
        r_packets = rt.configured_battle_reward_notifications(won, rew)
        drv.preflight(r_packets)
        dec_r = _decode_frames(self.codec, r_packets)
        self.assertTrue(_find_cmd(dec_r, 88019))
        hp_map = {h['hero_id']: h['hp_ratio'] for h in rew['heroes']}
        self.assertGreater(hp_map[1001], 4000)
        self.assertGreater(hp_map[1002], 5000)
        self.assertEqual(hp_map[1003], 10000)
        # 1200003 started with remaining==2 and decrements ONCE to remaining==1 across all windows of this battle!
        self.assertEqual(rew['mechanisms']['1200003']['remaining'], 1)
        self.assertEqual(rew['attrs'][3], won['attrs'][3])  # 1310022 sets battle gold=0
        self.assertEqual(rew['attrs'][4], won['attrs'][4] + 1)  # 1310015 fires ONCE
        self.assertEqual(rew['room_passed_count'], 1)

        # Claim Window 1 -> 1200003 stays at remaining==1, attrs[4] == won+1, room_passed_count == 1 (unfinished!)
        c1 = rew['pending']['payload']['candidates'][0]
        f_dom = rt.configured_followup_reward_domain(rew, rew['pending']['revision'], c1, drv.collection_set)
        mid, _e1, fr1 = rt.claim_configured_reward(
            rew, rew['pending']['revision'], c1, drv.collection_set, followup_choices=f_dom['candidates'][:3],
        )
        drv.preflight(fr1)
        self.assertEqual(mid['mechanisms']['1200003']['remaining'], 1)
        self.assertEqual(mid['attrs'][4], won['attrs'][4] + 1)
        self.assertEqual(mid['room_passed_count'], 1)

        # Claim Window 2 (last) -> room finishes (room_passed_count == 2), 1310022 moment=10 fires ONCE!
        c2 = mid['pending']['payload']['candidates'][0]
        done, _eff2, fr2 = rt.claim_configured_reward(
            mid, mid['pending']['revision'], c2, drv.collection_set,
        )
        drv.preflight(fr2)
        self.assertEqual(done['mechanisms']['1200003']['remaining'], 1)
        self.assertEqual(done['attrs'][4], won['attrs'][4] + 1)
        self.assertEqual(done['room_passed_count'], 2)
        self.assertIsNone(done['pending'])
        self.assertEqual(done['effect_runtime']['counters']['13100152']['moment_time'], 1)
        self.assertEqual(done['effect_runtime']['counters']['13100101']['moment_time'], 1)
        self.assertEqual(len(done['effect_runtime']['victory_receipts']), 1)

        # Next win (Col 3 battle/shop -> override 302 as Normal) consumes the 2nd remaining charge of 1200003 & emits 88021/88205!
        drv.state = done
        next_c = rt.check_node_selection if False else drv.open_nodes()[0]
        # Only test consumption if open node is battle (put 302 as normal in floor_overrides above by updating drv init).
        cur3 = rt.select_battle_node(drv.state, next_c)
        b3, id3 = rt.prepare_battle(cur3, battle_type=78, destination=next_c, battle_times=1, bid=80802, attempt=cur3['next_attempt'])
        w3, _e3, fw3 = rt.apply_battle_result(b3, id3, 1, None)
        drv.preflight(fw3)
        dom3 = rt.configured_primary_drop_domain(w3, branch='program', quality=1)
        rew3 = rt.prepare_configured_battle_reward(w3, {'branch': 'program', 'quality': 1}, dom3['candidates'][:3], 15, drv.collection_set)
        rp3 = rt.configured_battle_reward_notifications(w3, rew3)
        drv.preflight(rp3)
        dec3 = _decode_frames(self.codec, rp3)
        self.assertNotIn('1200003', rew3['mechanisms'])
        self.assertTrue(_find_cmd(dec3, 88021))
        self.assertTrue(_find_cmd(dec3, 88205))

    def test_cold_json_roundtrip_guards_zero_mutation_and_detached_outputs(self):
        tech = cfg_t._tech_closure((10399,))
        drv = _ConfiguredRewardDriver(self.codec, seed=909, unlocked_tech=tech)
        cur = rt.select_battle_node(drv.state, 102)
        bat, ident = rt.prepare_battle(cur, battle_type=78, destination=102, battle_times=1, bid=90901, attempt=1)
        won, _ev, fw = rt.apply_battle_result(bat, ident, 1, None)
        drv.preflight(fw)
        dom = rt.configured_primary_drop_domain(won, branch='program', quality=1)
        rew = rt.prepare_configured_battle_reward(
            won, {'branch': 'program', 'quality': 1}, dom['candidates'][:3], 15, drv.collection_set,
        )
        pick1 = rew['pending']['payload']['candidates'][0]
        rev1 = rew['pending']['revision']

        # Cold JSON roundtrip equivalence on configured_followup_reward_domain, claim_configured_reward, and initialization_notifications
        cold_rew = nat_t._json_cold_roundtrip(rew)
        live_follow = rt.configured_followup_reward_domain(rew, rev1, pick1, drv.collection_set)
        cold_follow = rt.configured_followup_reward_domain(cold_rew, rev1, pick1, drv.collection_set)
        self.assertEqual(live_follow, cold_follow)

        f_picks = live_follow['candidates'][:live_follow['count']]
        live_next, live_eff, live_fr = rt.claim_configured_reward(
            rew, rev1, pick1, drv.collection_set, followup_choices=f_picks,
        )
        cold_next, cold_eff, cold_fr = rt.claim_configured_reward(
            cold_rew, rev1, pick1, drv.collection_set, followup_choices=f_picks,
        )
        self.assertEqual(live_next, cold_next)
        self.assertEqual(live_eff, cold_eff)
        self.assertEqual(live_fr, cold_fr)
        rt.preflight_frames(self.codec, rt.initialization_notifications({'active': cold_rew}), 1)

        # Detached check: mutating returned domain candidates does not affect state
        live_follow['candidates'].append(999999)
        self.assertNotIn(999999, live_next['pending']['payload']['candidates'])

        # Guard checks with ZERO state mutation on invalid inputs!
        bad_head_leak = deepcopy(rew)
        bad_head_leak['pending']['kind'] = 'deferred_reward'
        snap = deepcopy(bad_head_leak)
        with self.assertRaises(ValueError):
            rt.validate_pending(bad_head_leak)
        with self.assertRaises(ValueError):
            rt.authorize_pending_action(bad_head_leak, 'reward', rev1, pick1)
        with self.assertRaises(ValueError):
            rt.claim_configured_reward(bad_head_leak, rev1, pick1, drv.collection_set, followup_choices=f_picks)
        self.assertEqual(bad_head_leak, snap)

        unoffered = next(x for x in rt.ALL_PROGRAM_IDS if x not in rew['pending']['payload']['candidates'])
        for bad_call in (
            lambda s: rt.claim_configured_reward(s, rev1 + 1, pick1, drv.collection_set, followup_choices=f_picks),
            lambda s: rt.claim_configured_reward(s, rev1, True, drv.collection_set, followup_choices=f_picks),
            lambda s: rt.claim_configured_reward(s, rev1, unoffered, drv.collection_set, followup_choices=f_picks),
            lambda s: rt.claim_configured_reward(s, rev1, pick1, drv.collection_set, followup_choices=None),
            lambda s: rt.claim_configured_reward(s, rev1, pick1, drv.collection_set, followup_choices=[f_picks[0], f_picks[0], f_picks[1]]),
            lambda s: rt.claim_configured_reward(s, rev1, pick1, drv.collection_set, followup_choices=[pick1, f_picks[0], f_picks[1]]),
            lambda s: rt.prepare_configured_battle_reward(s, {'branch': 'program', 'quality': 1, 'unknown': 1}, dom['candidates'][:3], 15),
        ):
            s_copy = deepcopy(rew)
            with self.assertRaises(ValueError):
                bad_call(s_copy)
            self.assertEqual(s_copy, rew)

        for bad_prep in (
            lambda s: rt.prepare_configured_battle_reward(s, {'branch': 'relic'}, dom['candidates'][:3], 15),
            lambda s: rt.prepare_configured_battle_reward(s, {'branch': 'program', 'quality': True}, dom['candidates'][:3], 15),
            lambda s: rt.prepare_configured_battle_reward(s, {'branch': 'program', 'quality': 1, 'unknown': 1}, dom['candidates'][:3], 15),
            lambda s: rt.prepare_configured_battle_reward(s, {'branch': 'program', 'quality': 1}, [], 15),
        ):
            w_copy = deepcopy(won)
            with self.assertRaises(ValueError):
                bad_prep(w_copy)
            self.assertEqual(w_copy, won)

        for tamper_key, tamper_val in (('run_id', 99999), ('map_id', 99999), ('node_id', 201), ('source_revision', rev1 + 5), ('drop_type', 1)):
            bad_q = deepcopy(rew)
            if tamper_key == 'drop_type':
                bad_q['pending']['queue'][0]['payload']['drop_type'] = tamper_val
            else:
                bad_q['pending']['queue'][0]['payload'][tamper_key] = tamper_val
            s_copy = deepcopy(bad_q)
            with self.assertRaises(ValueError):
                rt.claim_configured_reward(s_copy, rev1, pick1, drv.collection_set, followup_choices=f_picks)
            self.assertEqual(s_copy, bad_q)

    def test_real_prereq_10399_to_10503_battles_and_event_battle_to_4_slot_shop(self):
        # End-to-end real prereq closure 10399 -> 10403 -> 10503 without patching guards or faking metadata:
        # Col 1 (102): Normal battle (Win #1 -> 2 windows)
        # Col 2 (203): Elite battle (Win #2 -> 2 windows)
        # Col 3 (304): Shop (4 program slots from 10503 + 2 relic slots; buy slot 4 program!)
        # Col 4 (403): Event 30070 -> 300701 battle (Win #3 -> +1 battle_passed_count, guaranteed event_program)
        closure_10503 = cfg_t._tech_closure((10503,))
        self.assertTrue({10399, 10403, 10503} <= set(closure_10503))

        drv = _ConfiguredRewardDriver(
            self.codec,
            seed=10503,
            unlocked_tech=closure_10503,
            floor_overrides={
                304: {'node_type': 5, 'param': 0},
                403: {'node_type': 7, 'param': 30070},
            },
        )
        self.assertEqual(drv.state['attrs'].get(29), 1)
        self.assertEqual(drv.state['attrs'].get(13), 4)

        # 1. Col 1 (102) Normal battle -> Win #1 -> 2 windows
        h1, _i1, _fr1 = drv.fight_battle_until_win(102, branch='program', quality=1)
        self.assertEqual(len(h1), 2)
        self.assertEqual(drv.state['battle_passed_count'], 1)
        self.assertIn(203, drv.open_nodes())

        # 2. Col 2 (203) Elite battle -> Win #2 -> 2 windows
        h2, _i2, _fr2 = drv.fight_battle_until_win(203, branch='program', quality=2)
        self.assertEqual(len(h2), 2)
        self.assertEqual(drv.state['battle_passed_count'], 2)
        self.assertIn(304, drv.open_nodes())

        # 3. Col 3 (304) Shop -> verify 4 program slots + 2 relic slots from real 10503 prereq closure, buy slot 4!
        # Grant clean honest gold >= cost (or sell/pick gold from first 2 battles? Check actual coins earned vs slot 4 price):
        # Gold from Col 1 (40) + Col 2 (80) = 120; check if cheapest shop program fits or pick cheapest in slot 4!
        owned_tr = {t['id'] for t in drv.state['treasures']}
        owned_rel = set(drv.state['other_items'])
        unowned_progs = sorted(
            [t for t in rt.SHOP['treasures'] if t not in owned_tr],
            key=lambda t: (rt.compute_shop_price(t, rt.treasure_default_rarity(t), drv.state['attrs'], 100), t),
        )
        shop_progs = [unowned_progs[-1], unowned_progs[-2], unowned_progs[-3], unowned_progs[0]]
        shop_rels = [r for r in rt.SHOP['relics'] if r not in owned_rel][:2]
        shop_open = rt.open_basic_shop(drv.state, 304, shop_progs + shop_rels, 15, drv.collection_set)
        drv.preflight(rt.shop_open_notifications(shop_open, before=drv.state))
        offers = shop_open['pending']['payload']['offers']
        self.assertEqual(len(offers), 6)
        self.assertEqual([o['id'] for o in offers[:4]], shop_progs)

        bought, _beff, bframes = rt.buy_basic_shop_item(
            shop_open, shop_open['pending']['revision'], 4, drv.collection_set,
        )
        drv.preflight(bframes)
        self.assertIn(shop_progs[3], {t['id'] for t in bought['treasures']})
        left = rt.leave_basic_shop(bought, bought['pending']['revision'], 0, collection=drv.collection_set)
        drv.preflight(rt.shop_leave_notifications(left, before=bought))
        drv.state = left

        # 4. Col 4 (403) Event-to-battle (30070 -> 300701) -> Win #3 -> +1 battle_passed_count, 1 guaranteed program window
        self.assertIn(403, drv.open_nodes())
        opened, _oe, fo = rt.open_choice_event(drv.state, 403)
        drv.preflight(fo)
        opt_s, _ef, fopt = rt.choose_choice_event(opened, opened['pending']['revision'], 300701, collection=drv.collection_set)
        drv.preflight(fopt)
        bat_ev, id_ev = rt.prepare_battle(opt_s, battle_type=78, destination=403, battle_times=1, bid=105031, attempt=opt_s['next_attempt'])
        won_ev, _wev, fwev = rt.apply_battle_result(bat_ev, id_ev, 1, None)
        drv.preflight(fwev)
        self.assertEqual(won_ev['battle_passed_count'], 3)
        ev_dom = rt.configured_event_battle_drop_domain(won_ev)
        resolved_ev, _rev, frev = rt.resolve_configured_event_battle(
            won_ev, choices=drv.sample_candidates(ev_dom), collection=drv.collection_set, finish_gain=15,
        )
        drv.preflight(frev)
        drv.state = resolved_ev
        h4 = drv._drain_reward_queue()
        self.assertEqual(len(h4), 1)
        self.assertEqual((h4[0]['source'], h4[0]['drop_type']), ('event_program', 1))
        self.assertEqual(drv.state['battle_passed_count'], 3)

    def test_rework_pool_strict_types_deferred_bindings_and_unhashable_rejections(self):
        # 1. Public candidate helpers reject malformed/bool/unhashable inputs (no silent filtering, no TypeError)
        #    while still tolerating positive uint32 non-relic IDs (mechanisms, story 133xxxx, future type5).
        self.assertEqual(
            rt.configured_relic_candidates([1200001, 1330001, 1500001]),
            list(rt.APC_RELIC_IDS),
        )
        self.assertEqual(
            len(rt.configured_relic_candidates([1310001, 1200001, 1330001])),
            60,
        )
        for bad_relic_pool in (
            None,
            '1310001',
            {1310001: 1},
            [True],
            [False],
            ['1310001'],
            [{'id': 1310001}],
            [[1310001]],
            [0],
            [-1],
            [2**32],
        ):
            with self.assertRaises(ValueError):
                rt.configured_relic_candidates(bad_relic_pool)

        sample_prog = rt.ALL_PROGRAM_IDS[0]
        self.assertEqual(len(rt.configured_program_candidates([sample_prog, 1500001])), len(rt.ALL_PROGRAM_IDS) - 1)
        self.assertEqual(len(rt.configured_program_candidates([{'id': sample_prog, 'rare': 1}])), len(rt.ALL_PROGRAM_IDS) - 1)
        self.assertEqual(len(rt.configured_program_candidates([{'id': sample_prog}])), len(rt.ALL_PROGRAM_IDS) - 1)
        for bad_prog_pool in (
            None,
            'bad',
            {sample_prog: 1},
            [True],
            [False],
            ['1400001'],
            [[sample_prog]],
            [{}],
            [{'id': True}],
            [{'id': 0}],
            [{'id': sample_prog, 'rare': True}],
            [{'id': sample_prog, 'extra': 1}],
            [0],
            [-1],
            [2**32],
        ):
            with self.assertRaises(ValueError):
                rt.configured_program_candidates(bad_prog_pool)

        # 2. Prepare configured battle reward with 10399 -> verify save_id/floor/hidden descriptor bindings
        drv = _ConfiguredRewardDriver(self.codec, seed=707, unlocked_tech=FORMAL_LEGACY_ARCHIVE_11_TECH)
        cur = rt.select_battle_node(drv.state, 102)
        bat, ident = rt.prepare_battle(cur, battle_type=78, destination=102, battle_times=1, bid=70701, attempt=cur['next_attempt'])
        won, _e, _fr = rt.apply_battle_result(bat, ident, 1, None)
        dom = rt.configured_primary_drop_domain(won, branch='program', quality=1)
        rew = rt.prepare_configured_battle_reward(
            won, {'branch': 'program', 'quality': 1}, dom['candidates'][:3], 15, drv.collection_set,
        )
        pick1 = rew['pending']['payload']['candidates'][0]
        rev1 = rew['pending']['revision']
        d_payload = rew['pending']['queue'][0]['payload']
        self.assertEqual(d_payload['save_id'], rew['save_id'])
        self.assertEqual(d_payload['run_id'], rew['run_id'])
        self.assertEqual(d_payload['floor'], rew['floor'])
        self.assertIs(d_payload['hidden'], rew['hidden'])
        self.assertEqual(d_payload['map_id'], rew['map_id'])
        self.assertEqual(d_payload['node_id'], rew['node_id'])
        self.assertEqual(d_payload['source_revision'], rev1)
        follow = rt.configured_followup_reward_domain(rew, rev1, pick1, drv.collection_set)
        f_picks = follow['candidates'][:follow['count']]

        # 3. Cross-save_id, cross-floor, cross-hidden, and wrong-type descriptor rejections across ALL entrypoints
        other_save_id = '99999999-9999-4999-8999-999999999999'
        for mutate_desc in (
            lambda p: p.__setitem__('save_id', other_save_id),
            lambda p: p.__setitem__('save_id', 123),
            lambda p: p.__setitem__('floor', p['floor'] + 1),
            lambda p: p.__setitem__('floor', True),
            lambda p: p.__setitem__('hidden', not p['hidden']),
            lambda p: p.__setitem__('hidden', 0),
            lambda p: p.__setitem__('run_id', True),
            lambda p: p.__setitem__('source', []),
            lambda p: p.__setitem__('source', {'k': 1}),
            lambda p: p.__setitem__('reward_type', []),
            lambda p: p.__setitem__('drop_type', True),
            lambda p: p.__setitem__('drop_type', []),
        ):
            bad_s = deepcopy(rew)
            mutate_desc(bad_s['pending']['queue'][0]['payload'])
            snap = deepcopy(bad_s)
            for consumer in (
                lambda s: rt.validate_pending(s),
                lambda s: rt.initialization_notifications({'active': s}),
                lambda s: rt.configured_followup_reward_domain(s, rev1, pick1, drv.collection_set),
                lambda s: rt.claim_configured_reward(s, rev1, pick1, drv.collection_set, followup_choices=f_picks),
            ):
                with self.assertRaises(ValueError):
                    consumer(bad_s)
                self.assertEqual(bad_s, snap)

        # 4. Unhashable and bool values in pending kind/queue/head & helper args never leak TypeError or mutate state
        for mutate_pending in (
            lambda p: p.__setitem__('kind', []),
            lambda p: p.__setitem__('kind', {}),
            lambda p: p.__setitem__('kind', True),
            lambda p: p['queue'][0].__setitem__('kind', []),
            lambda p: p['queue'][0].__setitem__('kind', {}),
        ):
            bad_s = deepcopy(rew)
            mutate_pending(bad_s['pending'])
            snap = deepcopy(bad_s)
            for consumer in (
                lambda s: rt.validate_pending(s),
                lambda s: rt.initialization_notifications({'active': s}),
                lambda s: rt.configured_followup_reward_domain(s, rev1, pick1, drv.collection_set),
                lambda s: rt.claim_configured_reward(s, rev1, pick1, drv.collection_set, followup_choices=f_picks),
            ):
                with self.assertRaises(ValueError):
                    consumer(bad_s)
                self.assertEqual(bad_s, snap)

        for mutate_head in (
            lambda pl: pl.__setitem__('source', []),
            lambda pl: pl.__setitem__('source', {}),
            lambda pl: pl.__setitem__('source', True),
            lambda pl: pl.__setitem__('reward_type', []),
            lambda pl: pl.__setitem__('reward_type', {}),
            lambda pl: pl.__setitem__('drop_type', []),
            lambda pl: pl.__setitem__('drop_type', True),
            lambda pl: pl.__setitem__('candidates', [[pick1]]),
            lambda pl: pl.__setitem__('candidates', [{'id': pick1}]),
            lambda pl: pl.__setitem__('candidates', [True]),
            lambda pl: pl.__setitem__('new_flags', [True]),
            lambda pl: pl.__setitem__('step_gain', []),
            lambda pl: pl.__setitem__('step_gain', True),
        ):
            bad_s = deepcopy(rew)
            mutate_head(bad_s['pending']['payload'])
            snap = deepcopy(bad_s)
            for consumer in (
                lambda s: rt.initialization_notifications({'active': s}),
                lambda s: rt.configured_followup_reward_domain(s, rev1, pick1, drv.collection_set),
                lambda s: rt.claim_configured_reward(s, rev1, pick1, drv.collection_set, followup_choices=f_picks),
            ):
                with self.assertRaises(ValueError):
                    consumer(bad_s)
                self.assertEqual(bad_s, snap)

        for bad_call in (
            lambda s: rt.authorize_pending_action(s, [], rev1, [pick1]),
            lambda s: rt.authorize_pending_action(s, {}, rev1, [pick1]),
            lambda s: rt.authorize_pending_action(s, True, rev1, [pick1]),
            lambda s: rt.configured_followup_reward_domain(s, rev1, [], drv.collection_set),
            lambda s: rt.configured_followup_reward_domain(s, rev1, {'id': pick1}, drv.collection_set),
            lambda s: rt.claim_configured_reward(s, rev1, [], drv.collection_set, followup_choices=f_picks),
            lambda s: rt.claim_configured_reward(s, rev1, pick1, drv.collection_set, followup_choices=[[]]),
            lambda s: rt.claim_configured_reward(s, rev1, pick1, drv.collection_set, followup_choices=[True]),
        ):
            s_copy = deepcopy(rew)
            with self.assertRaises(ValueError):
                bad_call(s_copy)
            self.assertEqual(s_copy, rew)

        for bad_won in (
            lambda s: rt.configured_primary_drop_domain(s, branch=[], quality=1),
            lambda s: rt.configured_primary_drop_domain(s, branch={}, quality=1),
            lambda s: rt.configured_primary_drop_domain(s, branch=True, quality=1),
            lambda s: rt.configured_primary_drop_domain(s, branch='program', quality=[]),
            lambda s: rt.prepare_configured_battle_reward(s, {'branch': []}, dom['candidates'][:3], 15),
            lambda s: rt.prepare_configured_battle_reward(s, {'branch': 'program', 'quality': {}}, dom['candidates'][:3], 15),
            lambda s: rt.prepare_configured_battle_reward(s, {'branch': 'program', 'quality': 1}, [[]], 15),
            lambda s: rt.prepare_configured_battle_reward(s, {'branch': 'program', 'quality': 1}, [True], 15),
            lambda s: rt.prepare_configured_battle_reward(s, {'branch': 'program', 'quality': 1}, dom['candidates'][:3], True),
            lambda s: rt.prepare_configured_battle_reward(s, {'branch': 'program', 'quality': 1}, dom['candidates'][:3], []),
        ):
            w_copy = deepcopy(won)
            with self.assertRaises(ValueError):
                bad_won(w_copy)
            self.assertEqual(w_copy, won)

        bad_cand = deepcopy(rew)
        bad_cand['attrs'] = {}
        with self.assertRaises(ValueError):
            rt.configured_battle_reward_notifications(won, bad_cand)

        # 5. Event battle deferred_reward save_id/floor/hidden bindings & resolve_configured_event_battle bad inputs
        drv_ev = _ConfiguredRewardDriver(
            self.codec,
            seed=708,
            unlocked_tech=FORMAL_LEGACY_ARCHIVE_11_TECH,
            floor_overrides={302: {'node_type': 7, 'param': 30070}},
        )
        drv_ev.fight_battle_until_win(102, branch='program', quality=1)
        drv_ev.fight_battle_until_win(201, branch='relic')
        opened, _oe, _fo = rt.open_choice_event(drv_ev.state, 302)
        opt_s, _ef, _fopt = rt.choose_choice_event(opened, opened['pending']['revision'], 300701, collection=drv_ev.collection_set)
        # Keep battle_passed_count == 1 (simulating 1st battle on count <= 2) to verify event-battle deferred tech_10399 bindings.
        ev_under = deepcopy(opt_s)
        ev_under['battle_passed_count'] = 1
        bat_ev, id_ev = rt.prepare_battle(ev_under, battle_type=78, destination=302, battle_times=1, bid=70801, attempt=ev_under['next_attempt'])
        won_ev, _wev, _fwev = rt.apply_battle_result(bat_ev, id_ev, 1, None)
        self.assertEqual(won_ev['battle_passed_count'], 2)
        ev_dom = rt.configured_event_battle_drop_domain(won_ev)
        ev_picks = ev_dom['candidates'][:ev_dom['count']]
        for bad_ev_call in (
            lambda s: rt.resolve_configured_event_battle(s, choices=[[]], collection=drv_ev.collection_set, finish_gain=15),
            lambda s: rt.resolve_configured_event_battle(s, choices=[True], collection=drv_ev.collection_set, finish_gain=15),
            lambda s: rt.resolve_configured_event_battle(s, choices=ev_picks, collection=drv_ev.collection_set, finish_gain=True),
            lambda s: rt.resolve_configured_event_battle(s, choices=ev_picks, collection=drv_ev.collection_set, finish_gain=[]),
            lambda s: rt.resolve_configured_event_battle(s, choices=ev_picks, collection=[sample_prog], finish_gain=15),
        ):
            ev_copy = deepcopy(won_ev)
            with self.assertRaises(ValueError):
                bad_ev_call(ev_copy)
            self.assertEqual(ev_copy, won_ev)

        res_ev, _rev, _frev = rt.resolve_configured_event_battle(
            won_ev, choices=ev_picks, collection=drv_ev.collection_set, finish_gain=15,
        )
        ev_desc = res_ev['pending']['queue'][0]['payload']
        self.assertEqual(ev_desc['save_id'], res_ev['save_id'])
        self.assertEqual(ev_desc['run_id'], res_ev['run_id'])
        self.assertEqual(ev_desc['floor'], res_ev['floor'])
        self.assertIs(ev_desc['hidden'], res_ev['hidden'])
        self.assertEqual(ev_desc['map_id'], res_ev['map_id'])
        self.assertEqual(ev_desc['node_id'], res_ev['node_id'])


if __name__ == '__main__':
    unittest.main()
