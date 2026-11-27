"""Tests for shop/configured-reward/recruit exhaustion bounds and RunDecisions adapters."""
from copy import deepcopy
import hashlib
import json
import random
import unittest
from unittest.mock import patch

from v5_server.business import (
    h09_rogueteam as engine,
    h09_rogueteam_events as ev,
    h09_rogueteam_pool301 as relics,
    h09_rogueteam_preparation as preparation,
    h09_rogueteam_random as random_rules,
    h09_rogueteam_rules as rules,
)
from tests.network import (
    test_h09_rogueteam_configured_rewards as cfg_r_t,
    test_h09_rogueteam_configured_run as cfg_t,
    test_h09_rogueteam_deferred_choices as def_t,
    test_h09_rogueteam_natural_run as nat_t,
)


def _forbid_all_rng():
    return patch.multiple(
        random_rules,
        SystemRandom=lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError('unexpected external RNG')
        ),
    )


def _make_shop_state(*, unlocked_tech=(), missing_treasures=None, missing_relics=None,
                     with_1310004=False, with_1310054=False, with_1200001=False, gold=2000):
    state = def_t._configure_active_floor1(
        unlocked_tech=unlocked_tech, open_node_id=302, node_type=5, node_param=0, attrs1=10, attrs20=200)
    keep_treasures = set(missing_treasures or ())
    keep_relics = set(missing_relics or ())
    if with_1310004:
        keep_relics.discard(1310004)
    if with_1310054:
        keep_relics.discard(1310054)

    all_t = list(engine.SHOP['treasures'])
    if missing_treasures is not None:
        state['treasures'] = [
            {'id': pid, 'rare': engine._treasure_rarity(pid)}
            for pid in all_t if pid not in keep_treasures
        ]
    if missing_relics is not None:
        owned_r = [rid for rid in engine.SHOP['relics'] if rid not in keep_relics]
        state['other_items'] = []
        state['mechanisms'] = {}
        state['next_mechanism'] = 1
        state['effect_runtime'] = None
        state['effects'] = [row for row in state['effects'] if row.get('source_type') == 1]
        for rid in owned_r:
            state['other_items'].append(rid)
        if with_1310004 and 1310004 not in state['other_items']:
            state['other_items'].append(1310004)
        if with_1310054 and 1310054 not in state['other_items']:
            state['other_items'].append(1310054)
        relics.ensure_runtime(state)
        relics.sync_effects(state)
    else:
        if with_1310004:
            relics.apply_relic_acquisition(state, 1310004, frozenset())
        if with_1310054:
            relics.apply_relic_acquisition(state, 1310054, frozenset())

    if with_1310004:
        state['attrs'][24] = max(1, state['attrs'].get(24, 0))
    if with_1310054:
        state['attrs'][30] = max(1, state['attrs'].get(30, 0))
    if with_1200001:
        def_t._grant_mechanisms(state, [1200001])
    state['attrs'][6] = gold
    assert engine._basic_state_valid(state)
    return state


def _advance_to_configured_battle_victory(unlocked_tech=(), node_type=2, node_id=201, node_param=4101201,
                                          owned_all_programs=False, owned_all_relics=False,
                                          with_1310017=False, with_1310008=False, battle_passed_count=0):
    unlocked = cfg_t._tech_closure(unlocked_tech) if unlocked_tech else frozenset()
    _before, started = cfg_t._start_configured(unlocked=unlocked, difficulty=2, maximum=2)
    state = started['active']
    for node in state['nodes']:
        nid = node['node_id']
        if nid == 102 and node_id != 102:
            node['state'] = 3
        elif node['col'] == 1 and node_id != 102:
            node['state'] = 2
        elif nid == node_id:
            node['state'] = 0
            node['node_type'] = node_type
            node['param'] = node_param
        elif node['col'] == 2 and node_id in (201, 703):
            node['state'] = 2
    if node_id == 703:
        for col_nid in (201, 302, 401, 502, 603):
            target_n = next(n for n in state['nodes'] if n['node_id'] == col_nid)
            col = target_n['col']
            target_n['state'] = 3
            for peer in state['nodes']:
                if peer['col'] == col and peer['node_id'] != col_nid:
                    peer['state'] = 2
        n703 = next(n for n in state['nodes'] if n['node_id'] == 703)
        n703['state'] = 0
        n703['node_type'] = node_type
        n703['param'] = node_param
    state['battle_passed_count'] = battle_passed_count
    state['room_passed_count'] = battle_passed_count
    state['attrs'][1] = 10
    state['attrs'][20] = 200
    if owned_all_programs:
        state['treasures'] = [
            {'id': pid, 'rare': engine._treasure_rarity(pid)} for pid in engine.ALL_PROGRAM_IDS
        ]
    if owned_all_relics:
        state['other_items'] = list(engine.APC_RELIC_IDS)
        state['attrs'][19] = 1300
        state['attrs'][31] = 500
        state['attrs'][26] = 1
        state['attrs'][32] = 400
        relics.ensure_runtime(state)
        relics.sync_effects(state)
    else:
        if with_1310017:
            relics.apply_relic_acquisition(state, 1310017, frozenset())
        if with_1310008:
            relics.apply_relic_acquisition(state, 1310008, frozenset())
    assert engine._basic_state_valid(state)

    selected = engine.select_battle_node(state, node_id)
    fighting, identity = engine.prepare_battle(
        selected, battle_type=78, destination=node_id, battle_times=1, bid=90001, attempt=1)
    hero_ids = [h['hero_id'] for h in fighting['heroes']]
    won, _, _ = engine.apply_battle_result(
        fighting, identity, 1, cfg_r_t._synthetic_hp_report(hero_ids, {hid: 10000 for hid in hero_ids}))
    return won


def _make_configured_exempt_state(*, unlocked_tech=(10399, 10699), node_type=2, node_id=201,
                                  owned_all_programs=False, owned_all_relics=False,
                                  with_1310008=False, battle_passed_count=0):
    unlocked = cfg_t._tech_closure(unlocked_tech)
    _before, started = cfg_t._start_configured(unlocked=unlocked, difficulty=2, maximum=2)
    state = started['active']
    for node in state['nodes']:
        nid = node['node_id']
        if nid == 102 and node_id != 102:
            node['state'] = 3
        elif node['col'] == 1 and node_id != 102:
            node['state'] = 2
        elif nid == node_id:
            node['state'] = 0
            node['node_type'] = node_type
            node['param'] = 4101201 if node_type == 2 else 4101101
    state['battle_passed_count'] = battle_passed_count
    state['room_passed_count'] = battle_passed_count
    state['attrs'][1] = 10
    state['attrs'][20] = 200
    if owned_all_programs:
        state['treasures'] = [
            {'id': pid, 'rare': engine._treasure_rarity(pid)} for pid in engine.ALL_PROGRAM_IDS
        ]
    if owned_all_relics:
        state['other_items'] = list(engine.APC_RELIC_IDS)
        state['attrs'][19] = 1300
        state['attrs'][31] = 500
        state['attrs'][26] = 1
        state['attrs'][32] = 400
        relics.ensure_runtime(state)
        relics.sync_effects(state)
    elif with_1310008:
        relics.apply_relic_acquisition(state, 1310008, frozenset())
    assert engine._basic_state_valid(state)
    return state


class RogueExhaustionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = nat_t._load_codec()

    def _preflight(self, frames):
        checked = engine.preflight_frames(self.codec, frames, 1)
        self.assertEqual(len(checked), len(frames))
        return cfg_r_t._decode_frames(self.codec, frames)

    def _cold_replay(self, fn, tape):
        with _forbid_all_rng(), \
             patch('random.Random.randint', nat_t._forbid_rng), \
             patch('random.Random.choice', nat_t._forbid_rng), \
             patch('random.Random.sample', nat_t._forbid_rng), \
             patch('random.Random.random', nat_t._forbid_rng):
            replay = random_rules.Tape(tokens=tape.tokens)
            result = fn(replay)
            replay.finish()
        return result

    def test_rules_hashes_match_canonical_documents(self):
        prep_digest = hashlib.sha256(
            json.dumps(preparation.RULES_DOCUMENT, sort_keys=True, separators=(',', ':')).encode('utf-8')
        ).hexdigest()
        rules_digest = hashlib.sha256(
            json.dumps(rules.RULES_DOCUMENT, sort_keys=True, separators=(',', ':')).encode('utf-8')
        ).hexdigest()
        self.assertEqual(preparation.RULES_SHA256, prep_digest)
        self.assertEqual(rules.RULES_SHA256, rules_digest)
        self.assertIn('exhaustion_choices', preparation.RULES_DOCUMENT)
        self.assertIn('exhaustion_policy', rules.RULES_DOCUMENT)

    def test_shop_exhaustion_0_1_2_shortages_4plus4_discount_and_wire_omission(self):
        t_pool = list(engine.SHOP['treasures'])
        r_pool = list(engine.SHOP['relics'])

        cases = (
            # (label, tech, missing_treasures, missing_relics, choices, discounts, expected_wire_indices)
            ('base-1-treasure-shortage', (), t_pool[:1], r_pool[:3],
             [t_pool[0], 0, r_pool[0], r_pool[1]], None, [1, 3, 4]),
            ('base-2-relic-shortage', (), t_pool[:3], [],
             [t_pool[0], t_pool[1], 0, 0], None, [1, 2]),
            ('base-zero-prefix-and-both-1-shortage', (), t_pool[:1], r_pool[:1],
             [0, t_pool[0], 0, r_pool[0]], None, [2, 4]),
            ('base-full-exhaustion', (), [], [],
             [0, 0, 0, 0], None, []),
            ('tech-4plus4-mixed-shortage', (10503, 10803), t_pool[:2], r_pool[:1],
             [t_pool[0], 0, t_pool[1], 0, 0, r_pool[0], 0, 0], None, [1, 3, 6]),
            ('discount-1200001-zero-slot-100', (), t_pool[:1], r_pool[:1],
             [t_pool[0], 0, 0, r_pool[0]], [70, 100, 100, 60], [1, 4]),
        )

        for label, tech, miss_t, miss_r, choices, discounts, expected_indices in cases:
            with self.subTest(label=label):
                state = _make_shop_state(
                    unlocked_tech=tech,
                    missing_treasures=miss_t,
                    missing_relics=miss_r,
                    with_1200001=(discounts is not None),
                )
                snap = deepcopy(state)
                opened = engine.open_basic_shop(
                    state, 302, choices, 12, frozenset(), discounts=discounts)
                self.assertEqual(state, snap)
                offers = opened['pending']['payload']['offers']
                self.assertEqual([o['index'] for o in offers], list(range(1, len(choices) + 1)))
                for o, ch in zip(offers, choices):
                    if ch == 0:
                        self.assertEqual(o, {
                            'index': o['index'], 'id': 0, 'sold': True,
                            'rare': 0, 'discount': 100, 'is_new': 0,
                        })
                    else:
                        self.assertFalse(o['sold'])
                        self.assertGreater(o['id'], 0)

                # _shop_payload_valid allows id==0 even WITHOUT 1310004 (allow_restock=False).
                self.assertFalse(opened['attrs'].get(24, 0) > 0)
                self.assertTrue(engine._shop_payload_valid(
                    opened['pending']['payload'], allow_restock=False, state=opened))

                # Wire 88027 / 88001 omit id==0 without renumbering remaining indexes.
                frames = engine.shop_open_notifications(opened, before=state)
                decoded = self._preflight(frames)
                wire_shop = [p['shop_info'] for cmd, _m, p in decoded if cmd == 88027][0]
                self.assertEqual(wire_shop['event_type'], 7)
                wire_params = wire_shop.get('param_list', [])
                self.assertEqual([row['index'] for row in wire_params], expected_indices)
                self.assertTrue(all(row['param'] > 0 for row in wire_params))

                init_frames = engine.initialization_notifications({'active': opened})
                self._preflight(init_frames)
                pkt88001 = init_frames[0][1]
                self.assertEqual(pkt88001['shop_info'].get('param_list', []), wire_params)

                # Zero slot cannot be bought via authorize_pending_action or buy_basic_shop_item.
                rev = opened['pending']['revision']
                for idx, ch in enumerate(choices, 1):
                    if ch == 0:
                        before_buy = deepcopy(opened)
                        with self.assertRaisesRegex(ValueError, 'rogue-pending-action-invalid'):
                            engine.authorize_pending_action(opened, 'shop_buy', rev, idx)
                        with self.assertRaisesRegex(ValueError, 'rogue-pending-action-invalid'):
                            engine.buy_basic_shop_item(opened, rev, idx, frozenset())
                        self.assertEqual(opened, before_buy)

    def test_shop_rejects_fake_empty_and_bad_zero_discount_or_payload(self):
        t_pool = list(engine.SHOP['treasures'])
        r_pool = list(engine.SHOP['relics'])

        # Fake empty: 2 unowned treasures remain, cannot pad slot 2 with 0.
        s_fake = _make_shop_state(missing_treasures=t_pool[:2], missing_relics=r_pool[:2], with_1200001=True)
        snap = deepcopy(s_fake)
        with self.assertRaisesRegex(ValueError, 'rogue-shop-choices-invalid'):
            engine.open_basic_shop(
                s_fake, 302, [t_pool[0], 0, r_pool[0], r_pool[1]], 10, frozenset(),
                discounts=[80, 100, 70, 60])
        # Non-100 discount on zero slot when 1200001 active is rejected; 100 on non-zero slot rejected.
        s_disc = _make_shop_state(missing_treasures=t_pool[:1], missing_relics=r_pool[:2], with_1200001=True)
        with self.assertRaisesRegex(ValueError, 'rogue-shop-discount-invalid'):
            engine.open_basic_shop(
                s_disc, 302, [t_pool[0], 0, r_pool[0], r_pool[1]], 10, frozenset(),
                discounts=[80, 70, 70, 60])
        with self.assertRaisesRegex(ValueError, 'rogue-shop-discount-invalid'):
            engine.open_basic_shop(
                s_disc, 302, [t_pool[0], 0, r_pool[0], r_pool[1]], 10, frozenset(),
                discounts=[100, 100, 70, 60])
        self.assertEqual(s_fake, snap)

        # _shop_payload_valid rejects state=None on id=0, sold=False on id=0, and fake empties.
        real_open = engine.open_basic_shop(
            s_disc, 302, [t_pool[0], 0, r_pool[0], r_pool[1]], 10, frozenset(),
            discounts=[80, 100, 70, 60])
        self.assertFalse(engine._shop_payload_valid(real_open['pending']['payload'], state=None))
        bad_zero_flag = deepcopy(real_open['pending']['payload'])
        bad_zero_flag['offers'][1]['sold'] = False
        self.assertFalse(engine._shop_payload_valid(bad_zero_flag, state=real_open))

        fake_open_state = deepcopy(s_fake)
        fake_payload = deepcopy(real_open['pending']['payload'])
        fake_payload['discount_acquisition'] = 0
        for row in fake_payload['offers']:
            if row['id'] > 0:
                row['discount'] = 100
        self.assertFalse(engine._shop_payload_valid(fake_payload, state=fake_open_state))

        # Restock still preserves real non-zero sold=True slots alongside zero slots.
        s_restock = _make_shop_state(missing_treasures=t_pool[:1], missing_relics=r_pool[:2], with_1310004=True)
        opened_r = engine.open_basic_shop(s_restock, 302, [t_pool[0], 0, r_pool[0], r_pool[1]], 10, frozenset())
        sold_payload = deepcopy(opened_r['pending']['payload'])
        sold_payload['offers'][0]['sold'] = True
        sold_payload['offers'][0]['is_new'] = 0
        self.assertTrue(engine._shop_payload_valid(sold_payload, allow_restock=True, state=opened_r))

    def test_shop_partial_buy_and_refresh_exhaustion(self):
        t_pool = list(engine.SHOP['treasures'])
        r_pool = list(engine.SHOP['relics'])
        # 2 unowned treasures + 2 unowned relics, 1310054 refresh active, NO 1310004.
        state = _make_shop_state(
            missing_treasures=t_pool[:2], missing_relics=r_pool[:2], with_1310054=True, gold=5000)
        opened = engine.open_basic_shop(
            state, 302, [t_pool[0], t_pool[1], r_pool[0], r_pool[1]], 11, frozenset())
        bought, _beff, bframes = engine.buy_basic_shop_item(
            opened, opened['pending']['revision'], 1, frozenset())
        self._preflight(bframes)
        # Without 1310004, slot 1 keeps id with sold=True.
        self.assertEqual(bought['pending']['payload']['offers'][0]['id'], t_pool[0])
        self.assertTrue(bought['pending']['payload']['offers'][0]['sold'])

        # Fake empty on refresh is rejected (t_pool[1] still unowned).
        with self.assertRaisesRegex(ValueError, 'rogue-shop-choices-invalid'):
            engine.refresh_basic_shop(
                bought, bought['pending']['revision'], [0, 0, r_pool[0], r_pool[1]], frozenset())
        # Old pre-buy choice t_pool[0] is rejected because now owned.
        with self.assertRaisesRegex(ValueError, 'rogue-shop-choices-invalid'):
            engine.refresh_basic_shop(
                bought, bought['pending']['revision'], [t_pool[0], t_pool[1], r_pool[0], r_pool[1]], frozenset())

        refreshed, _reff, rframes = engine.refresh_basic_shop(
            bought, bought['pending']['revision'], [t_pool[1], 0, r_pool[0], r_pool[1]], frozenset())
        decoded = self._preflight(rframes)
        self.assertEqual(refreshed['pending']['payload']['offers'][1]['id'], 0)
        wire_shop = [p['shop_info'] for cmd, _m, p in decoded if cmd == 88027][0]
        self.assertEqual([row['index'] for row in wire_shop['param_list']], [1, 3, 4])

        left = engine.leave_basic_shop(refreshed, refreshed['pending']['revision'], 0)
        self._preflight(engine.shop_leave_notifications(left))
        self.assertIsNone(left['pending'])
        self.assertEqual(left['room_passed_count'], 5)

    def test_shop_restock_run_decisions_nonempty_empty_nested_gift_and_cold_replay(self):
        t_pool = list(engine.SHOP['treasures'])
        # Use sorted SHOP['relics'] items; ensure 1310006 is unowned and 1310004 is owned.
        # Keep treasures down to [t_slot1, t_slot2, g1, g2] where g1, g2 are unlocked ONLY via 1310006.
        pool1016_treasures = [
            tid for tid in sorted(engine.ALL_PROGRAM_IDS)
            if tid not in {t_pool[0], t_pool[1]} and engine._treasure_rarity(tid) <= 2
        ][:2]
        extra_t = next(
            tid for tid in sorted(engine.ALL_PROGRAM_IDS)
            if tid not in {t_pool[0], t_pool[1], *pool1016_treasures}
        )
        unowned_t = [t_pool[0], t_pool[1], extra_t] + pool1016_treasures
        unowned_r = [1310006, 1310001, 1310002, 1310003]

        state = _make_shop_state(
            missing_treasures=unowned_t,
            missing_relics=unowned_r,
            with_1310004=True,
            gold=5000,
        )
        opened = engine.open_basic_shop(
            state, 302, [t_pool[0], t_pool[1], 1310006, 1310001], 12, frozenset())
        # Give 1310006 nested gift intent granting pool1016_treasures.
        gift_intent = {'treasures': {'13100061': list(pool1016_treasures)}}

        # 1) Buy slot 3 (1310006): live RunDecisions picks restock from remaining unowned relics
        #    [1310002, 1310003], excluding 1310006 and slot 4's 1310001!
        live_tape1 = random_rules.Tape(rng=random.Random(17))
        decisions1 = preparation.RunDecisions(live_tape1)
        snap_before_b1 = deepcopy(opened)
        cold_opened = nat_t._json_cold_roundtrip(opened)
        after_b1, eff_b1, frames_b1 = engine.buy_basic_shop_item(
            opened, opened['pending']['revision'], 3, frozenset(),
            restock=decisions1, relic_intent=gift_intent,
        )
        self.assertEqual(opened, snap_before_b1)
        self._preflight(frames_b1)
        def_t._assert_no_decision_leak(self, after_b1, eff_b1, frames_b1)
        self.assertEqual(len(live_tape1.tokens), 2)
        new_relic_offer = after_b1['pending']['payload']['offers'][2]
        self.assertIn(new_relic_offer['id'], (1310002, 1310003))
        self.assertIn(new_relic_offer['discount'], (60, 70, 80, 90))
        for gid in pool1016_treasures:
            self.assertIn(gid, {t['id'] for t in after_b1['treasures']})

        cold_b1 = self._cold_replay(
            lambda t: engine.buy_basic_shop_item(
                deepcopy(cold_opened), cold_opened['pending']['revision'], 3, frozenset(),
                restock=preparation.RunDecisions(t), relic_intent=deepcopy(gift_intent),
            ),
            live_tape1,
        )
        self.assertEqual((after_b1, eff_b1, frames_b1), cold_b1)

        # 2) After 1310006 granted pool1016_treasures, ONLY extra_t remains eligible for treasure restock!
        #    Buying slot 1 MUST restock extra_t (never pool1016_treasures), and buying slot 1 again
        #    has empty eligible -> draws ZERO Tape tokens and sets slot 1 to zero offer!
        nonempty_t_tape = random_rules.Tape(rng=random.Random(23))
        after_b1_ext, _eff_ext, frames_ext = engine.buy_basic_shop_item(
            after_b1, after_b1['pending']['revision'], 1, frozenset(),
            restock=preparation.RunDecisions(nonempty_t_tape),
        )
        self._preflight(frames_ext)
        self.assertEqual(after_b1_ext['pending']['payload']['offers'][0]['id'], extra_t)
        self.assertNotIn(after_b1_ext['pending']['payload']['offers'][0]['id'], pool1016_treasures)
        self.assertEqual(len(nonempty_t_tape.tokens), 2)

        empty_tape = random_rules.Tape()
        with _forbid_all_rng():
            after_b2, eff_b2, frames_b2 = engine.buy_basic_shop_item(
                after_b1_ext, after_b1_ext['pending']['revision'], 1, frozenset(),
                restock=preparation.RunDecisions(empty_tape),
            )
        self.assertEqual(empty_tape.tokens, [])
        self.assertEqual(after_b2['pending']['payload']['offers'][0], {
            'index': 1, 'id': 0, 'sold': True, 'rare': 0, 'discount': 100, 'is_new': 0,
        })
        decoded_b2 = self._preflight(frames_b2)
        wire_b2 = [p['shop_info'] for cmd, _m, p in decoded_b2 if cmd == 88027][0]
        self.assertEqual([row['index'] for row in wire_b2['param_list']], [2, 3, 4])
        cold_b1_state = nat_t._json_cold_roundtrip(after_b1_ext)
        cold_b2 = self._cold_replay(
            lambda t: engine.buy_basic_shop_item(
                deepcopy(cold_b1_state), cold_b1_state['pending']['revision'], 1, frozenset(),
                restock=preparation.RunDecisions(t),
            ),
            empty_tape,
        )
        self.assertEqual((after_b2, eff_b2, frames_b2), cold_b2)

        # 3) Direct RunDecisions.shop_restock rejects stale/unordered domain and non-1310004 state;
        #    buy_basic_shop_item WITHOUT prior attrs[24]>0 ignores RunDecisions with ZERO draws
        #    even when buying 1310004 itself!
        s_no_1310004 = _make_shop_state(
            missing_treasures=t_pool[:3], missing_relics=[1310004, 1310001], with_1310004=False, gold=5000)
        op_no4 = engine.open_basic_shop(
            s_no_1310004, 302, [t_pool[0], t_pool[1], 1310004, 1310001], 10, frozenset())
        t_zero = random_rules.Tape()
        with _forbid_all_rng():
            bought_1310004, _, _ = engine.buy_basic_shop_item(
                op_no4, op_no4['pending']['revision'], 3, frozenset(),
                restock=preparation.RunDecisions(t_zero),
            )
        self.assertEqual(t_zero.tokens, [])
        self.assertTrue(bought_1310004['pending']['payload']['offers'][2]['sold'])
        self.assertEqual(bought_1310004['pending']['payload']['offers'][2]['id'], 1310004)
        # Explicit dict or lambda when not was_1310004 still raises.
        with self.assertRaisesRegex(ValueError, 'rogue-shop-restock-invalid'):
            engine.buy_basic_shop_item(
                op_no4, op_no4['pending']['revision'], 1, frozenset(), restock={'id': t_pool[2], 'discount': 70})
        with self.assertRaisesRegex(ValueError, 'rogue-shop-restock-invalid'):
            engine.buy_basic_shop_item(
                op_no4, op_no4['pending']['revision'], 1, frozenset(), restock=lambda *_a: None)

        # Stale / unsorted eligible or subclass/fake RunDecisions rejected cleanly.
        class _FakeDecisions(preparation.RunDecisions):
            pass

        with self.assertRaisesRegex(ValueError, 'rogue-shop-restock-invalid'):
            engine.buy_basic_shop_item(
                opened, opened['pending']['revision'], 3, frozenset(),
                restock=_FakeDecisions(random_rules.Tape(rng=random.Random(9))),
                relic_intent=gift_intent,
            )
        stale_eligible = sorted(pid for pid in engine.SHOP['treasures']
                                if pid not in {t['id'] for t in opened['treasures']} and pid not in (t_pool[0], t_pool[1]))
        with self.assertRaisesRegex(ValueError, 'rogue-effect-preparation-domain-invalid'):
            preparation.RunDecisions(random_rules.Tape()).shop_restock(opened, 1, list(reversed(stale_eligible)))
        with self.assertRaisesRegex(ValueError, 'rogue-effect-preparation-domain-invalid'):
            preparation.RunDecisions(random_rules.Tape()).shop_restock(op_no4, 1, [t_pool[2]])

    def test_configured_exhausted_primary_deferred_head_run_decisions_and_all_empty(self):
        # A) All 105 programs owned + Boss (wants boss_relic) -> primary domain count=0,
        #    deferred head (relic) resolved lazily via RunDecisions.reward_choices!
        won_boss = _advance_to_configured_battle_victory(
            node_type=3, node_id=703, node_param=4101301, owned_all_programs=True)
        live_tape_boss = random_rules.Tape(rng=random.Random(31))
        snap_boss = deepcopy(won_boss)
        cand_boss = engine.prepare_configured_battle_reward(
            won_boss, {'branch': 'program', 'quality': 3}, [], 12, frozenset(),
            deferred_head_choices=preparation.RunDecisions(live_tape_boss),
        )
        self.assertEqual(won_boss, snap_boss)
        def_t._assert_no_decision_leak(self, cand_boss)
        self.assertEqual(cand_boss['pending']['kind'], 'reward')
        self.assertEqual(cand_boss['pending']['payload']['source'], 'boss_relic')
        self.assertEqual(len(live_tape_boss.tokens), 3)
        cold_boss_state = nat_t._json_cold_roundtrip(won_boss)
        cold_boss = self._cold_replay(
            lambda t: engine.prepare_configured_battle_reward(
                deepcopy(cold_boss_state), {'branch': 'program', 'quality': 3}, [], 12, frozenset(),
                deferred_head_choices=preparation.RunDecisions(t),
            ),
            live_tape_boss,
        )
        self.assertEqual(cand_boss, cold_boss)

        # A2) All 105 programs owned + Elite + 1310017 -> primary domain count=0,
        #     deferred head (relic_1310017) resolved lazily via RunDecisions.reward_choices!
        won_e17 = _advance_to_configured_battle_victory(
            node_type=2, node_id=201, node_param=4101201,
            owned_all_programs=True, with_1310017=True,
        )
        tape_e17 = random_rules.Tape(rng=random.Random(37))
        cand_e17 = engine.prepare_configured_battle_reward(
            won_e17, {'branch': 'program', 'quality': 2}, [], 12, frozenset(),
            deferred_head_choices=preparation.RunDecisions(tape_e17),
        )
        self.assertEqual(cand_e17['pending']['payload']['source'], 'relic_1310017')
        self.assertEqual(len(tape_e17.tokens), 3)
        cold_e17_state = nat_t._json_cold_roundtrip(won_e17)
        self.assertEqual(cand_e17, self._cold_replay(
            lambda t: engine.prepare_configured_battle_reward(
                deepcopy(cold_e17_state), {'branch': 'program', 'quality': 2}, [], 12, frozenset(),
                deferred_head_choices=preparation.RunDecisions(t),
            ),
            tape_e17,
        ))

        # B) All 61 relics owned + tech 10399 (battle_passed_count<=2) + 1310008 weighted rarity
        #    on Elite relic branch (primary count=0) AND on enter_configured_exempt_room!
        won_elite = _advance_to_configured_battle_victory(
            unlocked_tech=(10399,), node_type=2, node_id=201, node_param=4101201,
            owned_all_relics=True, battle_passed_count=0)
        live_tape_elite = random_rules.Tape(rng=random.Random(43))
        cand_elite = engine.prepare_configured_battle_reward(
            won_elite, {'branch': 'relic'}, [], 13, frozenset(),
            deferred_head_choices=preparation.RunDecisions(live_tape_elite),
        )
        self.assertEqual(cand_elite['pending']['kind'], 'reward')
        self.assertEqual(cand_elite['pending']['payload']['source'], 'tech_10399')
        self.assertEqual(len(cand_elite['pending']['payload']['candidates']), 3)
        cold_elite_state = nat_t._json_cold_roundtrip(won_elite)
        self.assertEqual(cand_elite, self._cold_replay(
            lambda t: engine.prepare_configured_battle_reward(
                deepcopy(cold_elite_state), {'branch': 'relic'}, [], 13, frozenset(),
                deferred_head_choices=preparation.RunDecisions(t),
            ),
            live_tape_elite,
        ))

        exempt_state = _make_configured_exempt_state(
            unlocked_tech=(10399, 10699), node_type=2, node_id=201,
            owned_all_relics=True, battle_passed_count=0)
        live_tape_ex = random_rules.Tape(rng=random.Random(59))
        cand_ex, eff_ex, frames_ex = engine.enter_configured_exempt_room(
            exempt_state, 201, {'branch': 'relic'}, [], 14, frozenset(),
            deferred_head_choices=preparation.RunDecisions(live_tape_ex),
        )
        self._preflight(frames_ex)
        def_t._assert_no_decision_leak(self, cand_ex, eff_ex, frames_ex)
        self.assertEqual(cand_ex['pending']['payload']['source'], 'tech_10399')
        cold_ex_state = nat_t._json_cold_roundtrip(exempt_state)
        self.assertEqual((cand_ex, eff_ex, frames_ex), self._cold_replay(
            lambda t: engine.enter_configured_exempt_room(
                deepcopy(cold_ex_state), 201, {'branch': 'relic'}, [], 14, frozenset(),
                deferred_head_choices=preparation.RunDecisions(t),
            ),
            live_tape_ex,
        ))

        # C) All empty (both 105 programs & 61 relics owned): room finishes cleanly AND ignores
        #    RunDecisions deferred_head_choices with ZERO draws, while explicit list still fails!
        won_empty = _advance_to_configured_battle_victory(
            unlocked_tech=(10399,), node_type=2, node_id=201, node_param=4101201,
            owned_all_programs=True, owned_all_relics=True, battle_passed_count=0)
        t_all_empty = random_rules.Tape()
        with _forbid_all_rng():
            fin_empty = engine.prepare_configured_battle_reward(
                won_empty, {'branch': 'relic'}, [], 11, frozenset(),
                deferred_head_choices=preparation.RunDecisions(t_all_empty),
                mechanism_choices=preparation.RunDecisions(t_all_empty),
                finish_intent=preparation.RunDecisions(t_all_empty),
            )
        self.assertEqual(t_all_empty.tokens, [])
        self.assertIsNone(fin_empty['pending'])
        self.assertEqual(fin_empty['room_passed_count'], 1)
        with self.assertRaisesRegex(ValueError, 'rogue-battle-reward-choices-invalid'):
            engine.prepare_configured_battle_reward(
                won_empty, {'branch': 'relic'}, [], 11, frozenset(),
                deferred_head_choices=[],
            )

        # D) Primary non-empty ignores RunDecisions deferred_head_choices with ZERO draws,
        #    while explicit deferred_head_choices or RunDecisions subclass fails!
        won_primary = _advance_to_configured_battle_victory(
            unlocked_tech=(10399,), node_type=2, node_id=201, node_param=4101201,
            battle_passed_count=0)
        primary_domain = engine.configured_primary_drop_domain(won_primary, branch='relic')
        primary_choices = primary_domain['candidates'][:primary_domain['count']]
        t_primary_ignore = random_rules.Tape()
        with _forbid_all_rng():
            bound_primary = engine.prepare_configured_battle_reward(
                won_primary, {'branch': 'relic'}, primary_choices, 12, frozenset(),
                deferred_head_choices=preparation.RunDecisions(t_primary_ignore),
            )
        self.assertEqual(t_primary_ignore.tokens, [])
        self.assertEqual(bound_primary['pending']['payload']['source'], 'primary')
        with self.assertRaisesRegex(ValueError, 'rogue-battle-reward-choices-invalid'):
            engine.prepare_configured_battle_reward(
                won_primary, {'branch': 'relic'}, primary_choices, 12, frozenset(),
                deferred_head_choices=[],
            )

        class _FakeDecisions(preparation.RunDecisions):
            pass

        with self.assertRaisesRegex(ValueError, 'rogue-battle-reward-choices-invalid'):
            engine.prepare_configured_battle_reward(
                won_boss, {'branch': 'program', 'quality': 3}, [], 12, frozenset(),
                deferred_head_choices=_FakeDecisions(random_rules.Tape()),
            )
        with self.assertRaisesRegex(ValueError, 'rogue-battle-reward-choices-invalid'):
            engine.prepare_configured_battle_reward(
                won_boss, {'branch': 'program', 'quality': 3}, [], 12, frozenset(),
                deferred_head_choices=[engine.ALL_PROGRAM_IDS[0]],
            )

    def test_recruit_more_than_5_candidates_and_strict_opt_in_empty(self):
        # A) >5 real unheld candidates in both open_rest_room and 50010->500101 event flow.
        many_candidates = [1003, 1004, 1005, 1006, 1007, 1008, 1009, 1010, 1011, 1012]
        rest_state = def_t._configure_active_floor1(
            unlocked_tech=(), open_node_id=302, node_type=6, node_param=50010, attrs1=10, attrs20=200)
        relics.apply_relic_acquisition(rest_state, 1310041, frozenset())
        snap_rest = deepcopy(rest_state)

        opened_rest, meta_rest, frames_rest = engine.open_rest_room(
            rest_state, 302, many_candidates, 12, frozenset())
        self.assertEqual(rest_state, snap_rest)
        self._preflight(frames_rest)
        self.assertEqual(opened_rest['pending']['payload']['candidates'], many_candidates)
        self.assertEqual(len(opened_rest['pending']['payload']['candidates']), 10)
        self.assertEqual(meta_rest['max_pick'], 1)
        self._preflight(engine.initialization_notifications({'active': opened_rest}))

        # Reject >1024 candidates.
        with self.assertRaisesRegex(ValueError, 'rogue-rest-unsupported'):
            engine.open_rest_room(rest_state, 302, list(range(2000, 3025)), 12, frozenset())

        # Can pick hero at index 10 (>5).
        picked, peff, pframes = engine.recruit_rest_heroes(
            opened_rest, opened_rest['pending']['revision'], [many_candidates[-1]])
        self._preflight(pframes)
        self.assertEqual(peff['recruited'], [1012])
        self.assertGreater(peff['max_hp_bonus'], 0)
        self.assertEqual(picked['effect_runtime']['recruited_count'], 1)

        # B) Default rejects empty recruit and strict bool enforcement + reward/mechanism stay non-empty.
        with self.assertRaisesRegex(ValueError, 'rogue-pending-action-invalid'):
            engine.authorize_pending_action(opened_rest, 'recruit', opened_rest['pending']['revision'], [])
        with self.assertRaisesRegex(ValueError, 'rogue-pending-action-invalid'):
            engine.recruit_rest_heroes(opened_rest, opened_rest['pending']['revision'], [])
        for bad_flag in (1, 0, None, 'true'):
            with self.assertRaisesRegex(ValueError, 'rogue-pending-action-invalid'):
                engine.recruit_rest_heroes(
                    opened_rest, opened_rest['pending']['revision'], [], allow_empty=bad_flag)
            with self.assertRaisesRegex(ValueError, 'rogue-pending-action-invalid'):
                engine.authorize_pending_action(
                    opened_rest, 'recruit', opened_rest['pending']['revision'], [], allow_empty_recruit=bad_flag)
        self.assertEqual(opened_rest, engine.open_rest_room(rest_state, 302, many_candidates, 12, frozenset())[0])

        won_boss = _advance_to_configured_battle_victory(
            node_type=3, node_id=703, node_param=4101301, owned_all_programs=True)
        reward_pend = engine.prepare_configured_battle_reward(
            won_boss, {'branch': 'program', 'quality': 3}, [], 12, frozenset(),
            deferred_head_choices=preparation.RunDecisions(random_rules.Tape(rng=random.Random(7))),
        )
        for bad_opt in (True, 1):
            with self.assertRaisesRegex(ValueError, 'rogue-pending-action-invalid'):
                engine.authorize_pending_action(
                    reward_pend, 'reward', reward_pend['pending']['revision'], [], allow_empty_recruit=bad_opt)
            with self.assertRaisesRegex(ValueError, 'rogue-pending-action-invalid'):
                engine.authorize_pending_action(
                    reward_pend, 'reward', reward_pend['pending']['revision'],
                    [reward_pend['pending']['payload']['candidates'][0]], allow_empty_recruit=bad_opt)

        # C) Direct opt-in empty recruit finishes room with 0 bonus/recruited_count.
        before_heroes = deepcopy(opened_rest['heroes'])
        before_attr23 = opened_rest['attrs'][23]
        empty_done, empty_eff, empty_frames = engine.recruit_rest_heroes(
            opened_rest, opened_rest['pending']['revision'], [], allow_empty=True)
        self._preflight(empty_frames)
        self.assertIsNone(empty_done['pending'])
        self.assertEqual(empty_done['room_passed_count'], 5)
        self.assertEqual(empty_done['heroes'], before_heroes)
        self.assertEqual(empty_done['attrs'][23], before_attr23)
        self.assertEqual(empty_done['effect_runtime']['recruited_count'], 0)
        self.assertEqual(empty_eff['recruited'], [])
        self.assertEqual(empty_eff['max_hp_bonus'], 0)

        # D) 50010 -> 500101 with >5 candidates -> empty recruit (allow_empty=True) advances queue to 50011!
        opened_50010, _, _ = engine.open_rest_event(rest_state, 302)
        with self.assertRaisesRegex(ValueError, 'rogue-rest-unsupported'):
            engine.choose_rest_event(
                opened_50010, opened_50010['pending']['revision'], 500101,
                recruit_candidates=list(range(2000, 3025)), recruit_step_gain=12,
            )
        rec_ev, _, _ = engine.choose_rest_event(
            opened_50010, opened_50010['pending']['revision'], 500101,
            recruit_candidates=many_candidates, recruit_step_gain=12,
        )
        self.assertEqual(rec_ev['pending']['kind'], 'recruit')
        self.assertEqual(rec_ev['pending']['payload']['candidates'], many_candidates)
        self._preflight(engine.initialization_notifications({'active': rec_ev}))

        # Default rejects empty even with queued 50011.
        with self.assertRaisesRegex(ValueError, 'rogue-pending-action-invalid'):
            engine.recruit_rest_heroes(rec_ev, rec_ev['pending']['revision'], [])

        advanced, adv_eff, adv_frames = engine.recruit_rest_heroes(
            rec_ev, rec_ev['pending']['revision'], [], allow_empty=True)
        self._preflight(adv_frames)
        self.assertEqual(adv_eff['recruited'], [])
        self.assertEqual(adv_eff['max_hp_bonus'], 0)
        self.assertEqual(advanced['heroes'], before_heroes)
        self.assertEqual(advanced['attrs'][23], before_attr23)
        self.assertEqual(advanced['effect_runtime']['recruited_count'], 0)
        self.assertEqual(advanced['pending']['kind'], 'event')
        self.assertEqual(advanced['pending']['payload']['event_id'], 50011)
        self.assertIn(50011, advanced['event_runtime']['entered_events'])


if __name__ == '__main__':
    unittest.main()
