"""Pure + real Codec tests for all 55 pool301 relics (65 effects) and mechanism 1200004."""
from copy import deepcopy
import hashlib
from pathlib import Path
import random
import unittest
from uuid import uuid4

from v5_server.business import h09_rogueteam as rogue
from v5_server.business import h09_rogueteam_pool301 as p301
from v5_server.business.h09_rogueteam_rules import CLIENT_AFFIX_ITEMS, ITEMS, SHOP
from v5_server.network.codec import Codec


_SCHEMA_PATH = Path('v5_server/artifacts/app307-resource321-static/schema.json')


def _load_codec():
    raw = _SCHEMA_PATH.read_bytes()
    return Codec(raw, hashlib.sha256(raw).hexdigest())


def target_idx(state, nid):
    return next(i for i, n in enumerate(state['nodes']) if n['node_id'] == nid)


def _default_floor(floor=1):
    # FLOOR_LAYOUT: ((2, 4), (1, 3, 5), (2, 4), (1, 3, 5), (2, 4), (3,), (3,))
    # Nodes: 102,104 | 201,203,205 | 302,304 | 401,403,405 | 502,504 | 603 | 703
    choices = (
        [dict(node_type=1, param=4101101), dict(node_type=1, param=4101102)] +
        [dict(node_type=2, param=4101201), dict(node_type=2, param=4101202), dict(node_type=2, param=4101203)] +
        [dict(node_type=6, param=50010), dict(node_type=9, param=40010)] +
        [dict(node_type=7, param=10040), dict(node_type=7, param=10010), dict(node_type=1, param=4101103)] +
        [dict(node_type=9, param=40010), dict(node_type=2, param=4101204)] +
        [dict(node_type=5, param=0)] +
        [dict(node_type=3, param=4101301)]
    )
    return rogue.floor_intent(floor, choices)


def _fresh_run(heroes=(101, 102), attrs_override=None):
    save_id = str(uuid4())
    meta = {'_next_run': 1, 'active': None, 'unlocked_tech': [], 'single_cast_max': 0}
    hero_specs = [{'hero_id': h, 'temp_id': 0} for h in heroes]
    fi = _default_floor(1)
    started = rogue.start_default_run(
        meta, save_id, hero_specs, set(heroes) | {103, 104, 105}, fi, started_at=1700000000)
    state = started['active']
    if attrs_override:
        state['attrs'].update(attrs_override)
    return state


def _win_node(state, node_id, *, report=None, attempt=1, piggy_trigger=None,
              choices=None, step_gain=10, collection=frozenset(), relic_choices=None):
    state = rogue.select_battle_node(state, node_id, piggy_trigger=piggy_trigger)
    state, identity = rogue.prepare_battle(
        state, battle_type=78, destination=node_id, battle_times=1, bid=2**40 + attempt, attempt=attempt)
    state, _, notes = rogue.apply_battle_result(state, identity, 1, report)
    ntype = next(n for n in state['nodes'] if n['node_id'] == node_id)['node_type']
    if relic_choices is None and ntype == 3:
        avail = p301.pool301_candidates(state['other_items'])
        relic_choices = avail[:3]
    if choices is None:
        owned_t = {t['id'] for t in state['treasures']}
        need_sub = 3 if ntype == 3 else (2 if ntype == 2 else 1)
        need_cnt = max(1, state['attrs'].get(10, 3))
        choices = [int(k) for k, v in sorted(CLIENT_AFFIX_ITEMS.items())
                   if ITEMS[k]['sub_type'] == need_sub and int(k) not in owned_t][:need_cnt]
    before = state
    rewarded = rogue.prepare_battle_treasure_reward(
        state, choices, step_gain, collection, relic_choices=relic_choices)
    frames = rogue.battle_reward_notifications(before, rewarded)
    return rewarded, notes, frames


def _relic_intent_for(state, iid, rng):
    """Build caller-side deterministic intent for relics needing random treasure draws or upgrades."""
    tr_map = {}
    up_map = {}
    owned_tr = {t['id'] for t in state['treasures']}
    up_eligible = list(p301.upgradeable_treasure_ids(state['treasures']))
    for eff in p301.ITEM_EFFECTS[iid]:
        eid, moment, action, params = eff['id'], eff['moment'], eff['action'], eff['params']
        if moment == 1 and action == 1016:
            pool_id, low, high, count = params
            eligible = p301.pool_400_candidates(pool_id, low, high, owned_tr)
            want = min(count, len(eligible))
            if len(eligible) > want:
                picks = sorted(rng.sample(eligible, want))
            else:
                picks = list(eligible)
            tr_map[str(eid)] = picks
            owned_tr.update(picks)
        elif moment == 1 and action == 1012:
            _, count = params
            want = min(count, len(up_eligible))
            if len(up_eligible) > want:
                picks = list(rng.sample(up_eligible, want))
            else:
                picks = list(up_eligible)
            up_map[str(eid)] = picks
            for p in picks:
                up_eligible.remove(p)
    intent = {}
    if tr_map:
        intent['treasures'] = tr_map
    if up_map:
        intent['upgrades'] = up_map
    return intent or None


class RoguePool301Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = _load_codec()

    def _preflight(self, frames):
        raw = rogue.preflight_frames(self.codec, frames, 1)
        self.assertEqual(len(raw), len(frames))
        return raw

    def test_all_55_pool301_relics_sampleable_acquirable_and_codec_valid(self):
        rng = random.Random(20261113)
        state = _fresh_run()
        # Advance col 1 (102) -> col 2 (201) -> col 3 node 302 open!
        s, n1, f1 = _win_node(state, 102, attempt=1)
        self._preflight(n1 + f1)
        s, _, fc1 = rogue.claim_battle_treasure(s, s['pending']['revision'], s['pending']['payload']['candidates'][0], frozenset())
        self._preflight(fc1)

        s, n2, f2 = _win_node(s, 201, attempt=2)
        self._preflight(n2 + f2)
        s, _, fc2 = rogue.claim_battle_treasure(s, s['pending']['revision'], s['pending']['payload']['candidates'][0], frozenset())
        self._preflight(fc2)

        # Every single relic in POOL301_IDS (55 items) can be sampled uniformly excluding owned.
        sampled_all = set()
        owned = []
        sample_rng = random.Random(999)
        while True:
            eligible = p301.pool301_candidates(owned)
            if not eligible:
                self.assertEqual(sampled_all, set(p301.POOL301_IDS))
                self.assertEqual(len(sampled_all), 55)
                break
            pick = p301.sample_pool301_relic(owned, rng=sample_rng)
            self.assertIn(pick, eligible)
            self.assertNotIn(pick, owned)
            sampled_all.add(pick)
            owned.append(pick)
        self.assertIsNone(p301.sample_pool301_relic(owned, rng=sample_rng))

        # Individually acquire every single one of the 55 relics through claim_battle_relic,
        # checking exact other_items, projected effect_list, pool 401..406 sub-pool membership,
        # deterministic tape replay, and real Codec preflight of emitted frames.
        boss_state = deepcopy(s)
        boss_state['treasures'].extend([{'id': 1410105, 'rare': 1}, {'id': 1410106, 'rare': 1}])
        pool_checks = {
            1310034: 402, 1310035: 406, 1310036: 401,
            1310037: 405, 1310038: 404, 1310039: 403,
        }
        for iid in p301.POOL301_IDS:
            b = deepcopy(boss_state)
            b['nodes'][target_idx(b, 302)]['node_type'] = 3
            b['nodes'][target_idx(b, 302)]['param'] = 4101301
            other2 = [x for x in p301.POOL301_IDS if x != iid][:2]
            rewarded, _, rf = _win_node(b, 302, attempt=b['next_attempt'], relic_choices=[iid] + other2)
            self._preflight(rf)
            t_pick = rewarded['pending']['payload']['candidates'][0]
            rewarded, _, tf = rogue.claim_battle_treasure(rewarded, rewarded['pending']['revision'], t_pick, frozenset())
            self._preflight(tf)
            intent = _relic_intent_for(rewarded, iid, rng)
            claimed, eff, cf = rogue.claim_battle_relic(
                rewarded, rewarded['pending']['revision'], iid, frozenset(), relic_intent=intent)
            # Replay determinism with identical tape:
            claimed2, eff2, cf2 = rogue.claim_battle_relic(
                rewarded, rewarded['pending']['revision'], iid, frozenset(), relic_intent=intent)
            self.assertEqual((claimed, eff, cf), (claimed2, eff2, cf2))
            self._preflight(cf)
            self.assertIn(iid, claimed['other_items'])
            self.assertEqual(eff['collection_add'], iid)
            expected_eids = {e['id'] for e in p301.ITEM_EFFECTS[iid]}
            actual_eids = {e['effect_id'] for e in claimed['effects'] if e['source_id'] == iid}
            self.assertEqual(actual_eids, expected_eids, f'mismatch effect_list for {iid}')
            if iid in pool_checks:
                expected_pool = set(p301.pool_400_candidates(pool_checks[iid], 1, 3, ()))
                new_tids = {t['id'] for t in claimed['treasures']} - {t['id'] for t in rewarded['treasures']}
                self.assertEqual(len(new_tids), 1)
                self.assertTrue(new_tids <= expected_pool, f'{iid} picked {new_tids} not in {pool_checks[iid]}')
            snap = rogue.initialization_notifications({'active': claimed})
            self._preflight(snap)

    def test_mechanism_1200004_only_surprise_room_replay_and_empty_pool(self):
        rng = random.Random(1200004)
        s = _fresh_run()
        s['attrs'][1] = 90
        # Col 1 (102): reach threshold 100 and acquire mechanism 1200004 -> unlocks col 2 (201, 203, 205)
        s, _, _ = _win_node(s, 102, attempt=1)
        t_pick = s['pending']['payload']['candidates'][0]
        s, _, _ = rogue.claim_battle_treasure(
            s, s['pending']['revision'], t_pick, frozenset(), mechanism_choices=[1200001, 1200003, 1200004])
        claimed, _, mf = rogue.claim_threshold_mechanism(s, s['pending']['revision'], 1200004, frozenset())
        self._preflight(mf)
        self.assertIn(1200004, claimed['other_items'])
        self.assertIn('1200004', claimed['mechanisms'])

        # Col 2 (201) elite battle must NOT consume 1200004!
        after_b2, _, _ = _win_node(claimed, 201, attempt=2)
        t2 = after_b2['pending']['payload']['candidates'][0]
        after_b2, _, _ = rogue.claim_battle_treasure(after_b2, after_b2['pending']['revision'], t2, frozenset())
        self.assertIn(1200004, after_b2['other_items'])
        self.assertIn('1200004', after_b2['mechanisms'])

        # Col 3 (302) rest room must ALSO NOT consume 1200004! (Adjacent to 201: col 2 row 1 -> col 3 row 2=302,4=304)
        rested, _, _ = rogue.open_rest_room(after_b2, 302, [103], 10)
        rested, _, _ = rogue.recruit_rest_heroes(rested, rested['pending']['revision'], [103])
        self.assertIn(1200004, rested['other_items'])
        self.assertIn('1200004', rested['mechanisms'])

        # Col 4 (401) make it a surprise room (node_type=9) and open it -> triggers 1008 [301, 1] once!
        with self.assertRaises(ValueError):
            rogue.open_surprise_room(rested, 401)  # 401 is still node_type=7 here
        rested['nodes'][target_idx(rested, 401)]['node_type'] = 9
        rested['nodes'][target_idx(rested, 401)]['param'] = 40010
        sampled = p301.sample_pool301_relic(rested['other_items'], rng=rng)
        intent = _relic_intent_for(rested, sampled, rng)

        opened_a, eff_a, fa = rogue.open_surprise_room(
            rested, 401, chosen_relic=sampled, relic_intent=intent, collection=frozenset())
        self._preflight(fa)
        opened_b, eff_b, fb = rogue.open_surprise_room(
            rested, 401, chosen_relic=sampled, relic_intent=intent, collection=frozenset())
        self.assertEqual((opened_a, eff_a, fa), (opened_b, eff_b, fb))
        self.assertTrue(eff_a['consumed_1200004'])
        self.assertEqual(eff_a['action_1008'], [301, 1])
        self.assertEqual(eff_a['rewarded_relic'], sampled)
        self.assertNotIn(1200004, opened_a['other_items'])
        self.assertNotIn('1200004', opened_a['mechanisms'])
        self.assertIn(sampled, opened_a['other_items'])

        # Finish 401 -> Col 5 has 502 (node_type=9 surprise) -> must NOT re-trigger!
        finished, _, ff = rogue.finish_surprise_room(opened_a, 10, prior_owned=set(rested['other_items']))
        self._preflight(ff)
        with self.assertRaises(ValueError):
            rogue.open_surprise_room(finished, 502, chosen_relic=1310001)
        second_open, eff2, _ = rogue.open_surprise_room(finished, 502)
        self.assertFalse(eff2['consumed_1200004'])
        self.assertIsNone(eff2['action_1008'])
        self.assertIsNone(eff2['rewarded_relic'])

        # Empty pool case: all 55 pool301 relics owned + 1200004 active.
        full_state = deepcopy(claimed)
        full_state['other_items'] = list(p301.POOL301_IDS) + [1200004]
        p301.sync_effects(full_state)
        full_state['nodes'][target_idx(full_state, 201)]['node_type'] = 9
        full_state['nodes'][target_idx(full_state, 201)]['param'] = 40010
        with self.assertRaises(ValueError):
            rogue.open_surprise_room(full_state, 201, empty_pool_policy='fail')
        drained, eff_empty, f_empty = rogue.open_surprise_room(full_state, 201, empty_pool_policy='empty_queue')
        self._preflight(f_empty)
        self.assertTrue(eff_empty['consumed_1200004'])
        self.assertEqual(eff_empty['action_1008'], [301, 1])
        self.assertTrue(eff_empty['empty_pool'])
        self.assertIsNone(eff_empty['rewarded_relic'])
        self.assertNotIn(1200004, drained['other_items'])
        self.assertEqual(len([i for i in drained['other_items'] if i in p301.POOL301_ID_SET]), 55)

    def test_room_enter_periodic_gap_shop_and_no_gold_guard(self):
        # 1310040 immediate 2-upgrade cap=3 + 1310002/1310003/1310004/1310054 shop passives
        s = _fresh_run()
        s['attrs'][6] = 200
        s['treasures'] = [{'id': 1410101, 'rare': 1}, {'id': 1410102, 'rare': 2}, {'id': 1431201, 'rare': 3}]
        p301.apply_relic_acquisition(
            s, 1310040, frozenset(), relic_intent={'upgrades': {'13100401': [1410101, 1410102]}})
        self.assertEqual({t['id']: t['rare'] for t in s['treasures']}, {1410101: 2, 1410102: 3, 1431201: 3})

        p301.apply_relic_acquisition(s, 1310002, frozenset())
        p301.apply_relic_acquisition(s, 1310003, frozenset())
        p301.apply_relic_acquisition(s, 1310004, frozenset())
        p301.apply_relic_acquisition(s, 1310054, frozenset())

        # Enter shop at 102 (force node_type=5): 1310002 (+15) + 1310003 (+60) -> 275 gold
        s['nodes'][target_idx(s, 102)]['node_type'] = 5
        s['nodes'][target_idx(s, 102)]['param'] = 0
        shop = rogue.open_basic_shop(s, 102, [1410103, 1410104, 1310005, 1310007], 10, frozenset())
        self._preflight(rogue.shop_open_notifications(shop, before=s))
        self.assertEqual(shop['attrs'][6], 275)

        # Shop refresh (1310054): cost=20 -> expires 1310002 & increments refresh_times=1, cost=40!
        refreshed, ref_eff, rf = rogue.refresh_basic_shop(
            shop, shop['pending']['revision'], [1410105, 1410106, 1310018, 1310020], frozenset())
        self._preflight(rf)
        self.assertEqual(ref_eff['refresh_cost'], 20)
        self.assertEqual(refreshed['attrs'][6], 255)
        self.assertEqual(refreshed['pending']['payload']['refresh_times'], 1)
        self.assertEqual(refreshed['pending']['payload']['refresh_cost'], 40)
        self.assertFalse(p301.has_active_relic(refreshed, 1310002))
        self.assertTrue(any(e['effect_id'] == 13100021 and e['left_time'] == 0
                            for cmd, body in rf if cmd == 88017 for e in body['effect_list']))

        # Zero-cost shop buy must NOT expire 1310002!
        s0 = _fresh_run()
        p301.apply_relic_acquisition(s0, 1310002, frozenset())
        s0['attrs'][11] = 0
        s0['nodes'][target_idx(s0, 102)]['node_type'] = 5
        s0['nodes'][target_idx(s0, 102)]['param'] = 0
        shop0 = rogue.open_basic_shop(s0, 102, [1410103, 1410104, 1310007, 1310018], 10, frozenset())
        bought0, _, _ = rogue.buy_basic_shop_item(shop0, shop0['pending']['revision'], 1, frozenset())
        self.assertTrue(p301.has_active_relic(bought0, 1310002))

        # Shop pricing: ceil(ceil(base * attr11 / 1000) * discount / 100) + min-1 ONLY for 1200001!
        base_1310007 = SHOP['prices']['1310007']['price']  # 200: ceil(200*500/1000)=100, ceil(100*75/100)=75
        base_1410101 = SHOP['prices']['1410101']['prices'][0]  # 100: ceil(100*500/1000)=50, ceil(50*75/100)=38
        self.assertEqual(base_1310007, 200)
        self.assertEqual(base_1410101, 100)
        self.assertEqual(p301.compute_shop_price(1310007, 1, {11: 500}, 75, has_discount_mechanism=True), 75)
        self.assertEqual(p301.compute_shop_price(1410101, 1, {11: 500}, 75, has_discount_mechanism=True), 38)
        self.assertEqual(p301.compute_shop_price(1310007, 1, {11: 1}, 50, has_discount_mechanism=True), 1)
        self.assertEqual(p301.compute_shop_price(1310007, 1, {11: 0}, 50, has_discount_mechanism=True), 1)
        self.assertEqual(p301.compute_shop_price(1310007, 1, {11: 0}, 100, has_discount_mechanism=False), 0)

        # 1310004 restock on shop buy + empty restock slot graceful handling
        s4 = _fresh_run()
        s4['attrs'][6] = 1000
        p301.apply_relic_acquisition(s4, 1310004, frozenset())
        all_shop_tr = list(SHOP['treasures'])
        s4['treasures'] = [{'id': tid, 'rare': p301.treasure_default_rarity(tid)} for tid in all_shop_tr[:-3]]
        s4['nodes'][target_idx(s4, 102)]['node_type'] = 5
        s4['nodes'][target_idx(s4, 102)]['param'] = 0
        pick3 = all_shop_tr[-3:]
        shop4 = rogue.open_basic_shop(s4, 102, [pick3[0], pick3[1], 1310007, 1310018], 10, frozenset())
        b4, _, bf4 = rogue.buy_basic_shop_item(
            shop4, shop4['pending']['revision'], 1, frozenset(), restock={'id': pick3[2], 'discount': 70})
        self._preflight(bf4)
        self.assertEqual(b4['pending']['payload']['offers'][0]['id'], pick3[2])
        self.assertEqual(b4['pending']['payload']['offers'][0]['discount'], 70)
        b4_empty, _, bf4e = rogue.buy_basic_shop_item(b4, b4['pending']['revision'], 2, frozenset(), restock=None)
        self._preflight(bf4e)
        self.assertEqual(b4_empty['pending']['payload']['offers'][1]['id'], 0)
        self.assertTrue(b4_empty['pending']['payload']['offers'][1]['sold'])

        # 1310022 (no gold guard + gap=3 upgrade), 1310020 (+20% mechanism), 1310016 (gap=3 choice gift):
        g = _fresh_run()
        g['treasures'] = [{'id': 1410101, 'rare': 1}]
        g['attrs'][6] = 100
        p301.apply_relic_acquisition(g, 1310022, frozenset())
        p301.apply_relic_acquisition(g, 1310016, frozenset())
        p301.apply_relic_acquisition(g, 1310020, frozenset())
        p301.apply_relic_acquisition(g, 1310005, frozenset())  # blocked by 1310022!
        self.assertEqual(g['attrs'][6], 100)

        g['nodes'][target_idx(g, 102)]['node_type'] = 7
        g['nodes'][target_idx(g, 102)]['param'] = 10040
        g_ev1 = rogue.open_event_10040(g, 102)
        g_ev1 = rogue.choose_event_10040(g_ev1, g_ev1['pending']['revision'], 100402)
        g_ev1 = rogue.choose_event_10040(g_ev1, g_ev1['pending']['revision'], 100421)
        self.assertEqual(g_ev1['attrs'][6], 100)
        g1 = rogue.choose_event_10040(g_ev1, g_ev1['pending']['revision'], 0, finish_gain=10, collection=frozenset())
        self._preflight(rogue.event_notifications(g1, opening=False, before=g_ev1))
        self.assertEqual(g1['attrs'][1], 12)  # 1310020 +20%
        self.assertEqual(g1['mech_total'], 12)
        self.assertEqual(g1['treasures'][0]['rare'], 1)

        g1['nodes'][target_idx(g1, 201)]['node_type'] = 7
        g1['nodes'][target_idx(g1, 201)]['param'] = 10010
        g_ev2 = rogue.open_event_10010(g1, 201)
        g_ev2 = rogue.choose_event_10010(g_ev2, g_ev2['pending']['revision'], 100101)
        g2 = rogue.choose_event_10010(g_ev2, g_ev2['pending']['revision'], 0, finish_gain=10, collection=frozenset())
        self.assertEqual(g2['treasures'][0]['rare'], 1)

        g2['nodes'][target_idx(g2, 302)]['node_type'] = 7
        g2['nodes'][target_idx(g2, 302)]['param'] = 10010
        g_ev3 = rogue.open_event_10010(g2, 302)
        g_ev3 = rogue.choose_event_10010(g_ev3, g_ev3['pending']['revision'], 100101)
        g3 = rogue.choose_event_10010(
            g_ev3, g_ev3['pending']['revision'], 0, finish_gain=10, collection=frozenset(),
            finish_intent={'pool301_gift': 1310007})
        ef3 = rogue.event_notifications(g3, opening=False, before=g_ev3)
        self._preflight(ef3)
        self.assertEqual(g3['treasures'][0]['rare'], 2)  # 1310022 gap=3 upgrade
        self.assertIn(1310007, g3['other_items'])       # 1310016 gap=3 gift
        self.assertEqual(g3['attrs'][7], 9)             # 2 start + 2 (100101) + 2 (100101) + 3 (1310007)

        # Causal guard: acquiring 1310022 in a shop at room #3 MUST NOT trigger room #3 upgrade on itself!
        c3 = _fresh_run()
        c3['treasures'] = [{'id': 1410101, 'rare': 1}]
        c3['room_passed_count'] = 2
        c3['attrs'][6] = 500
        c3['nodes'][target_idx(c3, 102)]['node_type'] = 5
        c3['nodes'][target_idx(c3, 102)]['param'] = 0
        cs = rogue.open_basic_shop(c3, 102, [1410102, 1410103, 1310022, 1310007], 10, frozenset())
        cs, _, _ = rogue.buy_basic_shop_item(cs, cs['pending']['revision'], 3, frozenset())
        self.assertIn(1310022, cs['other_items'])
        cs = rogue.leave_basic_shop(cs, cs['pending']['revision'], 0)
        # Moment counter started AFTER buying 1310022 (though shop exit ran 13100222 ONCE -> moment_time=1, not 3!).
        self.assertEqual(cs['treasures'][0]['rare'], 1)

    def test_1054_1055_1056_1310056_1310017_1310045_1310012_and_exact_hp_policy(self):
        # 1) 1310012 (+50% alive heal on entering rest), 1310018 (+2 recruit slots = 3), 1310041 (1055)
        s = _fresh_run(heroes=(101, 102))
        s['heroes'][0]['hp_ratio'] = 2000
        s['heroes'][1]['hp_ratio'] = 0
        p301.apply_relic_acquisition(s, 1310012, frozenset())
        p301.apply_relic_acquisition(s, 1310018, frozenset())
        p301.apply_relic_acquisition(s, 1310041, frozenset())
        self.assertEqual(s['attrs'][23], 1000)
        s['nodes'][target_idx(s, 102)]['node_type'] = 6
        s['nodes'][target_idx(s, 102)]['param'] = 50010
        rested, r_eff, rf = rogue.open_rest_room(s, 102, [103, 104, 105], 10)
        self._preflight(rf)
        self.assertEqual(r_eff['max_pick'], 3)
        self.assertTrue(r_eff['healed'])
        self.assertEqual(rested['heroes'][0]['hp_ratio'], 7000)
        self.assertEqual(rested['heroes'][1]['hp_ratio'], 0)
        recruited, rec_eff, rcf = rogue.recruit_rest_heroes(rested, rested['pending']['revision'], [103, 104])
        self._preflight(rcf)
        self.assertEqual(rec_eff['max_hp_bonus'], 240)
        self.assertEqual(recruited['attrs'][23], 1240)

        # 2) 1310010 (1054): missing HP report -> no heal/no maxHP; full HP -> 0 maxHP; injured + 1310011 -> exact maxHP
        b_state = _fresh_run(heroes=(101, 102))
        b_state['heroes'][0]['hp_ratio'] = 5000
        b_state['heroes'][1]['hp_ratio'] = 5000
        p301.apply_relic_acquisition(b_state, 1310010, frozenset())
        p301.apply_relic_acquisition(b_state, 1310011, frozenset())
        no_hp, n0, f0 = _win_node(b_state, 102, report=None, attempt=1)
        self._preflight(n0 + f0)
        self.assertEqual([h['hp_ratio'] for h in no_hp['heroes']], [5000, 5000])
        self.assertEqual(no_hp['attrs'][23], 1000)
        full_hp, n1, f1 = _win_node(
            b_state, 102, attempt=1,
            report={'characters': [{'hero_id': 101, 'hp': 100, 'max_hp': 100},
                                   {'hero_id': 102, 'hp': 100, 'max_hp': 100}]})
        self._preflight(n1 + f1)
        self.assertEqual(full_hp['attrs'][23], 1000)
        inj_hp, n2, f2 = _win_node(
            b_state, 102, attempt=1,
            report={'characters': [{'hero_id': 101, 'hp': 500, 'max_hp': 1000},
                                   {'hero_id': 102, 'hp': 500, 'max_hp': 1000}]})
        self._preflight(n2 + f2)
        self.assertEqual([h['hp_ratio'] for h in inj_hp['heroes']], [6000, 6000])
        self.assertEqual(inj_hp['attrs'][23], 1030)

        # 3) 1310046 (1056): next 2 wins swap to 4101101, loss does not consume, 2nd win gives +300g & expires,
        #    AND 1310017 (elite win extra relic queue) + 1310009 (+1 -> 4 battle treasure candidates)!
        sil = _fresh_run()
        sil['attrs'][6] = 100
        p301.apply_relic_acquisition(sil, 1310046, frozenset())
        p301.apply_relic_acquisition(sil, 1310017, frozenset())
        p301.apply_relic_acquisition(sil, 1310009, frozenset())  # +1 -> 4 candidates!
        self.assertEqual(sil['attrs'][10], 4)
        sil = rogue.select_battle_node(sil, 102)
        self.assertEqual(next(n for n in sil['nodes'] if n['node_id'] == 102)['param'], 4101101)
        sil, id1 = rogue.prepare_battle(sil, battle_type=78, destination=102, battle_times=1, bid=11, attempt=1)
        sil, _, _ = rogue.apply_battle_result(sil, id1, 2, None)
        self.assertEqual(sil['effect_runtime']['silence_remaining'], 2)
        self.assertTrue(p301.has_active_relic(sil, 1310046))

        sil, id2 = rogue.prepare_battle(sil, battle_type=78, destination=102, battle_times=1, bid=12, attempt=2)
        sil, _, _ = rogue.apply_battle_result(sil, id2, 1, None)
        sil = rogue.prepare_battle_treasure_reward(sil, [1410101, 1410102, 1410103, 1410104], 10, frozenset())
        self.assertEqual(sil['effect_runtime']['silence_remaining'], 1)
        self.assertEqual(sil['attrs'][6], 140)
        sil, _, tf1 = rogue.claim_battle_treasure(sil, sil['pending']['revision'], 1410101, frozenset())
        self._preflight(tf1)

        # Col 2 (201) is ELITE -> silenced to 4101101 AND 1310017 extra relic + 4 tier-2 treasures!
        sil = rogue.select_battle_node(sil, 201)
        self.assertEqual(next(n for n in sil['nodes'] if n['node_id'] == 201)['param'], 4101101)
        sil, id3 = rogue.prepare_battle(sil, battle_type=78, destination=201, battle_times=1, bid=13, attempt=3)
        sil, _, _ = rogue.apply_battle_result(sil, id3, 1, None)
        before_win2 = sil
        sil = rogue.prepare_battle_treasure_reward(
            sil, [1420101, 1420102, 1420103, 1420201], 10, frozenset(), relic_choices=[1310007, 1310008, 1310001])
        bf_win2 = rogue.battle_reward_notifications(before_win2, sil)
        self._preflight(bf_win2)
        self.assertEqual(sil['effect_runtime']['silence_remaining'], 0)
        self.assertFalse(p301.has_active_relic(sil, 1310046))
        self.assertEqual(sil['attrs'][6], 140 + 80 + 300)
        self.assertEqual(len(sil['pending']['queue']), 1)
        sil, _, _ = rogue.claim_battle_treasure(sil, sil['pending']['revision'], 1420101, frozenset())
        sil, _, rf_win2 = rogue.claim_battle_relic(sil, sil['pending']['revision'], 1310007, frozenset())
        self._preflight(rf_win2)
        self.assertEqual(sil['attrs'][7], 5)

        # 4) 1310056 piggy swap to 4105101 & remove +400 attr 32
        pig = _fresh_run()
        p301.apply_relic_acquisition(pig, 1310056, frozenset())
        self.assertEqual(pig['attrs'][32], 400)
        with self.assertRaises(ValueError):
            rogue.select_battle_node(pig, 102, piggy_trigger=None)
        pig_swapped = rogue.select_battle_node(pig, 102, piggy_trigger=True)
        self.assertEqual(next(n for n in pig_swapped['nodes'] if n['node_id'] == 102)['param'], 4105101)
        self.assertFalse(p301.has_active_relic(pig_swapped, 1310056))
        self.assertNotIn(32, pig_swapped['attrs'])

        # 5) 1310045 (+50% gold & disaster node 11 wipes gold on completion) + 1310008 (-1 -> 2 drops)
        d = _fresh_run()
        d['attrs'][6] = 100
        p301.apply_relic_acquisition(d, 1310045, frozenset())
        p301.apply_relic_acquisition(d, 1310008, frozenset())
        self.assertEqual(d['attrs'][10], 2)
        d['nodes'][target_idx(d, 102)]['node_type'] = 11
        d['nodes'][target_idx(d, 102)]['param'] = 4106013
        d = rogue.select_battle_node(d, 102)
        d, did = rogue.prepare_battle(d, battle_type=78, destination=102, battle_times=1, bid=99, attempt=1)
        d, _, _ = rogue.apply_battle_result(d, did, 1, None)
        d_settled, d_eff, d_frames = rogue.settle_disaster_battle(d, 10)
        self._preflight(d_frames)
        self.assertEqual(d_eff['coin_num'], 60)
        self.assertEqual(d_settled['attrs'][6], 0)

        # 6) Resurrection attr 4 + 1310014 + 1310015 cap 1 & win +1 revive
        rev = _fresh_run()
        p301.apply_relic_acquisition(rev, 1310014, frozenset())
        self.assertEqual(rev['attrs'][4], 2)
        p301.apply_relic_acquisition(rev, 1310015, frozenset())
        self.assertEqual(rev['attrs'][5], 1)
        self.assertEqual(rev['attrs'][4], 1)
        rev = rogue.select_battle_node(rev, 102)
        rev, rid1 = rogue.prepare_battle(rev, battle_type=78, destination=102, battle_times=1, bid=200, attempt=1)
        rev, _, rn = rogue.apply_battle_result(rev, rid1, 1, {'resurrect_times': 1})
        self._preflight(rn)
        self.assertEqual(rev['attrs'][4], 0)
        rev = rogue.prepare_battle_treasure_reward(rev, [1410101, 1410102, 1410103], 10, frozenset())
        self.assertEqual(rev['attrs'][4], 1)

        # Discrepancy & 13200062 non-masking checks
        self.assertEqual(p301.POOL301_EFFECTS[13100121]['params'], [1, 500])
        self.assertIn('1320006', ITEMS)
        kept = _fresh_run()
        kept['other_items'] = [1320006]
        kept['effects'] = [{'effect_id': 13200062, 'source_type': 0, 'source_id': 1320006,
                            'calc_value': 0, 'moment_time': 0, 'left_time': 9999, 'trigger_cd': 0}]
        self.assertIn(13200062, {e['effect_id'] for e in p301.project_effect_list(kept)})

        # Positive 1310005 (+50% gold), 1310008 (attrs 10/16/17), 1310013 (immediate heal + attr 23),
        # and retroactive 1310041 (attr 23 after prior real recruit) + 1310022 causal guard on claim_battle_relic
        pos = _fresh_run(heroes=(101, 102))
        pos['attrs'][6] = 200
        pos['heroes'][0]['hp_ratio'] = 3000
        p301.apply_relic_acquisition(pos, 1310005, frozenset())
        self.assertEqual(pos['attrs'][6], 300)
        p301.apply_relic_acquisition(pos, 1310008, frozenset())
        self.assertEqual((pos['attrs'][10], pos['attrs'][16], pos['attrs'][17]), (2, 70, 40))
        p301.apply_relic_acquisition(pos, 1310013, frozenset())
        self.assertEqual(pos['heroes'][0]['hp_ratio'], 8000)
        self.assertEqual(pos['attrs'][23], 1250)
        # Retroactive 1310041 after 1 real rest recruit:
        pos['nodes'][target_idx(pos, 102)]['node_type'] = 6
        pos['nodes'][target_idx(pos, 102)]['param'] = 50010
        pr, _, _ = rogue.open_rest_room(pos, 102, [103], 10)
        pr, _, _ = rogue.recruit_rest_heroes(pr, pr['pending']['revision'], [103])
        p301.apply_relic_acquisition(pr, 1310041, frozenset())
        self.assertEqual(pr['attrs'][23], 1370)  # 1250 + 120 * 1
        self.assertEqual(pr['effect_runtime']['counters']['13100411']['moment_time'], 1)
        # Causal guard on claim_battle_relic: claiming 1310022 leaves its 13100222 counter at 0 on that room
        cb = deepcopy(pr)
        cb['nodes'][target_idx(cb, 201)]['node_type'] = 3
        cb['nodes'][target_idx(cb, 201)]['param'] = 4101301
        cb['treasures'] = [{'id': 1410105, 'rare': 1}]
        cb, _, _ = _win_node(cb, 201, attempt=1, relic_choices=[1310022, 1310006, 1310007])
        cb, _, _ = rogue.claim_battle_treasure(cb, cb['pending']['revision'], cb['pending']['payload']['candidates'][0], frozenset())
        cb, _, _ = rogue.claim_battle_relic(cb, cb['pending']['revision'], 1310022, frozenset())
        self.assertEqual(cb['effect_runtime']['counters']['13100222']['moment_time'], 0)

    def test_every_single_one_of_the_65_pool301_effects_accounted_and_exercised(self):
        all_65 = set(p301.POOL301_EFFECTS)
        self.assertEqual(len(all_65), 65)
        action_set = {eff['action'] for eff in p301.POOL301_EFFECTS.values()}
        self.assertEqual(action_set, {1001, 1002, 1004, 1008, 1012, 1016, 1052, 1054, 1055, 1056})
        for eid, eff in sorted(p301.POOL301_EFFECTS.items()):
            if eff['action'] in (1004, 1052):
                iid = eid // 10
                s = _fresh_run()
                s['treasures'] = [{'id': 1410101, 'rare': 1}]
                before_attrs = deepcopy(s['attrs'])
                p301.apply_relic_acquisition(s, iid, frozenset())
                self.assertIn(eid, {e['effect_id'] for e in s['effects']})
                if all(e['action'] in (1004, 1052) for e in p301.ITEM_EFFECTS[iid]):
                    self.assertEqual(s['attrs'], before_attrs)


if __name__ == '__main__':
    unittest.main()
