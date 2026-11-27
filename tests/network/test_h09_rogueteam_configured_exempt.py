"""Package B2 tests: technology 10699 (attrs[28]=2) battle exemption, wire param=0 masking, 28-node full closure, and Codec preflight.

Note: BattleReport inputs used here are synthetic automation fixtures for server
reducer and protocol verification, not live client or battle-server captures.
"""

from copy import deepcopy
import hashlib
from pathlib import Path
import random
import unittest
from unittest.mock import patch

from v5_server.business import (
    h09_rogueteam as rt,
    h09_rogueteam_events as ev,
    h09_rogueteam_pool301 as p301,
    h09_rogueteam_progression as prog,
    h09_rogueteam_rules as rules,
)
from v5_server.network.codec import Codec
from tests.network import (
    test_h09_rogueteam_configured_rewards as b1_t,
    test_h09_rogueteam_configured_run as cfg_t,
    test_h09_rogueteam_natural_run as nat_t,
)


ALL_28_TECH = tuple(sorted(int(k) for k in prog.DATA['skill_tree']))


def _forbid_rng():
    def _boom(*_args, **_kwargs):
        raise AssertionError('RNG must not be called inside configured exemption reducers or renderers')

    return patch.multiple(
        random,
        Random=_boom,
        choice=_boom,
        sample=_boom,
        randint=_boom,
        randrange=_boom,
        random=_boom,
    )


def _node_param_map(map_info):
    return {row['node_id']: row['param'] for row in map_info}


def _find_cmd(decoded, command):
    return [payload for cmd, _name, payload in decoded if cmd == command]


def _make_b2_floor_graph(*, floor=1, overrides=None):
    # Distinct non-fallback stages prove exact original stage preservation (never 4101101/4101201 fallback).
    s1 = rt.FLOOR_ROOMS[f'{1000 + floor}']['params']
    s2 = rt.FLOOR_ROOMS[f'{2000 + floor}']['params']
    base_overrides = {
        102: {'node_type': 1, 'param': s1[1]},
        104: {'node_type': 1, 'param': s1[2]},
        201: {'node_type': 2, 'param': s2[5]},
        203: {'node_type': 2, 'param': s2[1]},
        205: {'node_type': 2, 'param': s2[2]},
        302: {'node_type': 2, 'param': s2[3]},
        304: {'node_type': 1, 'param': s1[0]},
        403: ({'node_type': 9, 'param': rt.FLOOR_ROOMS['9001']['params'][0]}
              if floor == 1 else {'node_type': 8, 'param': rt.FLOOR_ROOMS['8002']['params'][0]}),
        502: {'node_type': 5, 'param': 0},
        504: {'node_type': 1, 'param': s1[1]},
        603: ({'node_type': 6, 'param': rt.FLOOR_ROOMS['6001']['params'][0]}
              if floor == 1 else {'node_type': 5, 'param': 0}),
    }
    if overrides:
        base_overrides.update(overrides)
    return rt.floor_intent(floor, nat_t._build_floor_choices(floor, overrides=base_overrides))


class RogueTeamConfiguredExemptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = Path(b1_t._SCHEMA_PATH).read_bytes()
        cls.codec = Codec(raw, hashlib.sha256(raw).hexdigest())

    def _preflight(self, packets):
        return b1_t._decode_frames(self.codec, packets)

    def _start_run(self, *, unlocked=ALL_28_TECH, difficulty=2, maximum=2, heroes=None, floor_graph=None):
        floor = _make_b2_floor_graph(floor=1) if floor_graph is None else floor_graph
        meta = cfg_t._metadata(unlocked)
        hero_rows = heroes or [{'hero_id': 1001, 'temp_id': 0, 'hp_ratio': 10000}]
        run = rt.start_configured_run(
            meta, nat_t._SAVE_ID, hero_rows, set(nat_t._OWNED_HEROES), floor,
            started_at=1700001000, difficulty=difficulty, maximum_difficulty=maximum,
        )
        return meta, run

    def test_full_28_node_unlock_cost_204_and_pure_wire_mask_render(self):
        self.assertEqual(len(ALL_28_TECH), 28)
        self.assertEqual(sum(prog.DATA['skill_tree'][str(nid)]['cost'] for nid in ALL_28_TECH), 204)
        self.assertEqual(rt._UNSUPPORTED_CONFIGURED_TECH, frozenset())

        _meta, run = self._start_run()
        state = run['active']
        self.assertEqual(state['attrs'][28], 2)
        self.assertEqual(state['attrs'][29], 1)
        self.assertEqual(state['attrs'][13], 4)
        self.assertEqual(state['attrs'][12], 4)
        self.assertEqual(state['exempted_nodes'], [])

        # Private nodes always hold real stages; wire render masks uncompleted (1, 2) to param=0 with zero RNG/mutation.
        priv_before = _node_param_map(state['nodes'])
        self.assertEqual(priv_before[102], 4101102)
        self.assertEqual(priv_before[203], 4101202)
        self.assertEqual(priv_before[703], 4101301)
        snap_before = deepcopy(state)
        with _forbid_rng():
            packets = rt.initialization_notifications({'active': state})
        self.assertEqual(state, snap_before)
        decoded = self._preflight(packets)
        body88001 = _find_cmd(decoded, 88001)[0]
        wire_params = _node_param_map(body88001['map_info'])
        self.assertEqual(wire_params[102], 0)
        self.assertEqual(wire_params[104], 0)
        self.assertEqual(wire_params[201], 0)
        self.assertEqual(wire_params[203], 0)
        self.assertEqual(wire_params[302], 0)
        self.assertEqual(wire_params[504], 0)
        self.assertEqual(wire_params[703], 4101301)  # Boss is never masked/exempt
        self.assertEqual(wire_params[403], 40010)    # Surprise/Recover keep original params
        self.assertEqual(wire_params[603], 50010)
        self.assertEqual(wire_params[502], 0)        # Shop naturally param=0

    def test_two_exemptions_wire_masking_through_pending_and_exact_3rd_restore(self):
        _m2, r2 = self._start_run()
        s = r2['active']
        ev.apply_any_relic_acquisition(s, 1310017, frozenset())
        rt._restore_configured_technology_effects(r2['active'], s)
        collection = frozenset()

        # Auto-exemption active -> normal/elite real battle select & prepare rejected.
        with self.assertRaisesRegex(ValueError, 'rogue-node-exempt-required'):
            rt.select_battle_node(s, 102)
        b_fake = deepcopy(s)
        b_fake['node_id'] = 102
        with self.assertRaisesRegex(ValueError, 'rogue-node-exempt-required'):
            rt.prepare_battle(b_fake, battle_type=78, destination=102, battle_times=1, bid=50001, attempt=1)
        self.assertEqual(b_fake['battle_attempt'], s['battle_attempt'])

        # Exemption #1 on normal node 102 (4101102): choose 30% relic branch + tech_10399 drop_type=2 deferred!
        with _forbid_rng():
            dom1 = rt.configured_exemption_drop_domain(s, 102, branch='relic')
            self.assertEqual((dom1['reward_type'], dom1['drop_type'], dom1['source'], dom1['count']),
                             ('relic', 1, 'primary', 3))
            self.assertEqual(len(dom1['candidates']), 60)  # 61 APC relics - 1310017
            picks1 = sorted(dom1['candidates'][:dom1['count']])
            s1, eff1, f1 = rt.enter_configured_exempt_room(s, 102, {'branch': 'relic'}, picks1, 15, collection)
        d1 = self._preflight(f1)
        self.assertEqual(eff1['after_quota'], 1)
        self.assertEqual(eff1['battle_passed_count'], 1)
        self.assertEqual(eff1['battle_gold'], 40)
        self.assertEqual(eff1['exemption'], {
            'save_id': s['save_id'], 'run_id': s['run_id'], 'floor': 1, 'hidden': False,
            'map_id': 1, 'node_id': 102, 'original_stage': 4101102, 'before_quota': 2,
        })
        self.assertIsNone(s1['battle_attempt'])
        self.assertIsNone(s1['battle_victory'])
        self.assertEqual(s1['attrs'][28], 1)
        self.assertEqual(next(n for n in s1['nodes'] if n['node_id'] == 102)['param'], 4101102)
        self.assertEqual(_find_cmd(d1, 88033)[0], {'treasure_num': 1, 'relic_num': 1, 'coin_num': 40})
        self.assertEqual(_node_param_map(_find_cmd(d1, 88003)[0]['map_info'])[102], 0)
        self.assertEqual(_node_param_map(_find_cmd(d1, 88003)[0]['map_info'])[203], 0)

        # Claim head #1 (primary relic), followup tech_10399 computed AFTER claim, claim head #2 -> finishes room 102.
        with _forbid_rng():
            f_dom1 = rt.configured_followup_reward_domain(s1, s1['pending']['revision'], picks1[0], collection)
            self.assertEqual((f_dom1['reward_type'], f_dom1['drop_type'], f_dom1['source'], f_dom1['count']),
                             ('program', 2, 'tech_10399', 3))
            follow1 = f_dom1['candidates'][:f_dom1['count']]
            s1_mid, _e1m, f1m = rt.claim_configured_reward(
                s1, s1['pending']['revision'], picks1[0], collection, followup_choices=follow1,
            )
            self._preflight(f1m)
            collection = collection | {picks1[0]}
            s1_done, _e1d, f1d = rt.claim_configured_reward(
                s1_mid, s1_mid['pending']['revision'], follow1[0], collection,
            )
        d1d = self._preflight(f1d)
        self.assertIsNone(s1_done['pending'])
        self.assertEqual(s1_done['room_passed_count'], 1)
        # Completed node 102 restores original stage 4101102 on wire, while uncompleted 201..504 stay masked at 0 (quota=1).
        wire1d = _node_param_map(_find_cmd(d1d, 88003)[0]['map_info'])
        self.assertEqual(wire1d[102], 4101102)
        self.assertEqual(wire1d[201], 0)
        self.assertEqual(wire1d[203], 0)

        # Exemption #2 on elite node 203 (4101202): quota drops 1 -> 0!
        # Must still mask active node 203 param=0 UNTIL pending finishes, while immediately restoring 201/205/302/504!
        # Also MUST NOT grant relic_1310017 on exempt elite win, ONLY primary + tech_10399!
        with _forbid_rng():
            dom2 = rt.configured_exemption_drop_domain(s1_done, 203, branch='program', quality=2)
            self.assertEqual((dom2['reward_type'], dom2['drop_type'], dom2['source']), ('program', 1, 'primary'))
            self.assertTrue(all(ev.ITEMS[str(i)]['sub_type'] >= 2 for i in dom2['candidates']))
            picks2 = dom2['candidates'][:dom2['count']]
            s2, eff2, f2 = rt.enter_configured_exempt_room(s1_done, 203, {'branch': 'program', 'quality': 2}, picks2, 15, collection)
        d2 = self._preflight(f2)
        self.assertEqual(eff2['after_quota'], 0)
        self.assertEqual(eff2['battle_passed_count'], 2)
        self.assertEqual(eff2['battle_gold'], rt._battle_gold_amount(s1_done, 2))
        self.assertEqual(s2['attrs'][28], 0)
        # Only 1 primary program + 1 tech_10399 program = 2 treasure windows, 0 relic windows (NO 1310017)!
        self.assertEqual(_find_cmd(d2, 88033)[0], {'treasure_num': 2, 'relic_num': 0, 'coin_num': eff2['battle_gold']})
        self.assertFalse(any(e.get('payload', {}).get('source') == 'relic_1310017' for e in s2['pending']['queue']))
        # Wire param invariants when attrs[28] == 0 and 203 is pending:
        wire2_88003 = _node_param_map(_find_cmd(d2, 88003)[0]['map_info'])
        wire2_88001 = _node_param_map(_find_cmd(d2, 88001)[0]['map_info'])
        wire2_init = _node_param_map(_find_cmd(self._preflight(rt.initialization_notifications({'active': s2})), 88001)[0]['map_info'])
        for wire in (wire2_88003, wire2_88001, wire2_init):
            self.assertEqual(wire[203], 0)        # Active exempted node stays 0 during pending!
            self.assertEqual(wire[201], 4101206)  # Locked sibling restores exact original stage!
            self.assertEqual(wire[205], 4101203)  # Locked elite sibling restores exact original stage!
            self.assertEqual(wire[302], 4101204)  # Future elite restores exact original stage (NOT 4101201 fallback)!
            self.assertEqual(wire[504], 4101102)  # Future normal restores exact original stage (NOT 4101101 fallback)!

        # Finish both pending windows on 203 -> wire 203 immediately restores exact original stage 4101202!
        with _forbid_rng():
            f_dom2 = rt.configured_followup_reward_domain(s2, s2['pending']['revision'], picks2[0], collection)
            follow2 = f_dom2['candidates'][:f_dom2['count']]
            s2_mid, _e2m, f2m = rt.claim_configured_reward(
                s2, s2['pending']['revision'], picks2[0], collection, followup_choices=follow2,
            )
            self._preflight(f2m)
            self.assertEqual(_node_param_map(_find_cmd(self._preflight(f2m), 88003)[0]['map_info'])[203], 0)
            s2_done, _e2d, f2d = rt.claim_configured_reward(
                s2_mid, s2_mid['pending']['revision'], follow2[0], collection,
            )
        d2d = self._preflight(f2d)
        self.assertIsNone(s2_done['pending'])
        self.assertEqual(_node_param_map(_find_cmd(d2d, 88003)[0]['map_info'])[203], 4101202)

        # Quota exhausted -> node 302 must reject exemption and enter normal battle cleanly with real stage 4101204!
        with self.assertRaisesRegex(ValueError, 'rogue-exempt-quota-exhausted'):
            rt.configured_exemption_drop_domain(s2_done, 302, branch='program', quality=2)
        with self.assertRaisesRegex(ValueError, 'rogue-exempt-quota-exhausted'):
            rt.enter_configured_exempt_room(s2_done, 302, {'branch': 'program', 'quality': 2}, [follow2[0]], 15, collection)
        b3_sel = rt.select_battle_node(s2_done, 302)
        self.assertEqual(next(n for n in b3_sel['nodes'] if n['node_id'] == 302)['param'], 4101204)
        b3_prep, b3_id = rt.prepare_battle(
            b3_sel, battle_type=78, destination=302, battle_times=1, bid=50302, attempt=b3_sel['next_attempt'],
        )
        self.assertEqual(b3_id['stage'], 4101204)
        b3_win, _ew3, fw3 = rt.apply_battle_result(b3_prep, b3_id, 1, None)
        self._preflight(fw3)
        self.assertEqual(b3_win['battle_passed_count'], 3)
        dom3 = rt.configured_primary_drop_domain(b3_win, branch='program', quality=2)
        rew3 = rt.prepare_configured_battle_reward(b3_win, {'branch': 'program', 'quality': 2}, dom3['candidates'][:3], 15, collection)
        # 3rd win gets 1310017 (real elite!) and NO tech_10399 (count == 3 > 2).
        self.assertEqual([e['payload']['source'] for e in rew3['pending']['queue']], ['relic_1310017'])

    def test_boss_final_disaster_event_never_exempt_and_threshold_keeps_mask(self):
        # Single-node state fixtures confirm Boss (3), Final (4 / 4103301), Disaster (11), Shop (5), Rest (6), Event (7) never exempt.
        _m, r_base = self._start_run()
        for ntype, param in ((3, 4101301), (4, 4103301), (11, 4106013), (5, 0), (6, 50010), (7, 10010)):
            snap = deepcopy(r_base['active'])
            snap['nodes'] = [{'node_id': 102, 'col': 1, 'row': 2, 'node_type': ntype, 'state': 0, 'param': param, 'next_id_list': []}]
            before_snap = deepcopy(snap)
            with self.assertRaisesRegex(ValueError, 'rogue-node-not-exempt-eligible'):
                rt.configured_exemption_drop_domain(snap, 102, branch='relic')
            with self.assertRaisesRegex(ValueError, 'rogue-node-not-exempt-eligible'):
                rt.enter_configured_exempt_room(snap, 102, {'branch': 'relic'}, [], 15)
            self.assertEqual(snap, before_snap)

            # Real Boss/Final/Disaster STILL enter battle normally even when attrs[28] == 2!
            if ntype in (3, 4, 11):
                entered = rt.select_battle_node(snap, 102)
                self.assertEqual(entered['attrs'][28], 2)
                self.assertEqual(len(entered['exempted_nodes']), 0)
                if ntype == 4:
                    b4, i4 = rt.prepare_battle(entered, battle_type=78, destination=102, battle_times=1, bid=60004, attempt=1)
                    w4, _e4, fw4 = rt.apply_battle_result(b4, i4, 1, None)
                    self._preflight(fw4)
                    self.assertEqual(w4['attrs'][28], 2)

        # Verify threshold mechanism on 2nd exemption when drop pools are exhausted keeps node param=0 until mechanism claimed!
        _m2, run = self._start_run(unlocked=cfg_t._tech_closure((10699,)))
        s = run['active']
        dom1 = rt.configured_exemption_drop_domain(s, 102, branch='relic')
        p1 = dom1['candidates'][:3]
        s1, _, _ = rt.enter_configured_exempt_room(s, 102, {'branch': 'relic'}, p1, 15)
        fd1 = rt.configured_followup_reward_domain(s1, s1['pending']['revision'], p1[0], frozenset())
        fp1 = fd1['candidates'][:fd1['count']]
        s1, _, _ = rt.claim_configured_reward(s1, s1['pending']['revision'], p1[0], frozenset(), followup_choices=fp1)
        s1, _, _ = rt.claim_configured_reward(s1, s1['pending']['revision'], fp1[0], frozenset())
        # Trigger threshold on col 2 adjacent node 203 (4101202) with all 61 relics & 105 programs owned!
        s1['attrs'][1] = s1['attrs'][20] - 10
        for rid in (1310001, 1310045, 1310022, 1310056):
            if rid not in s1['other_items']:
                p301.apply_relic_acquisition(s1, rid, frozenset())
        s1['other_items'] = sorted(rt.APC_RELIC_IDS)
        s1['treasures'] = [{'id': tid, 'rare': rt._treasure_rarity(tid)} for tid in rt.ALL_PROGRAM_IDS]
        rt._restore_configured_technology_effects(run['active'], s1)
        mech_choices = [1200001, 1200002, 1200003]
        dom2 = rt.configured_exemption_drop_domain(s1, 203, branch='relic')
        self.assertEqual((dom2['candidates'], dom2['count']), ([], 0))
        s2, eff2, f2 = rt.enter_configured_exempt_room(
            s1, 203, {'branch': 'relic'}, [], 15, mechanism_choices=mech_choices,
        )
        d2 = self._preflight(f2)
        self.assertEqual(s2['pending']['kind'], 'mechanism')
        self.assertFalse(eff2['room_finished'])
        self.assertEqual(_node_param_map(_find_cmd(d2, 88003)[0]['map_info'])[203], 0)
        self.assertEqual(_node_param_map(_find_cmd(d2, 88003)[0]['map_info'])[302], 4101204)
        s2_done, _em, f2m = rt.claim_threshold_mechanism(s2, s2['pending']['revision'], 1200003, frozenset())
        d2m = self._preflight(f2m)
        self.assertIsNone(s2_done['pending'])
        self.assertEqual(_node_param_map(_find_cmd(d2m, 88003)[0]['map_info'])[203], 4101202)

    def test_gold_positive_heal_1310010_1310015_1200003_1310046_and_1310056_compat(self):
        heroes = [
            {'hero_id': 1001, 'temp_id': 0, 'hp_ratio': 10000},
            {'hero_id': 1002, 'temp_id': 0, 'hp_ratio': 10000},
            {'hero_id': 1003, 'temp_id': 0, 'hp_ratio': 10000},
        ]
        _m, run = self._start_run(unlocked=cfg_t._tech_closure((10699, 10201)), heroes=heroes)
        s = run['active']
        # Acquire 1310001 (+30% gold), 1310045 (+50% gold), 1310011 (+10% heal -> attrs[18]=120),
        # 1310010 (maxHP on report), 1310015 (+1 revive charge), 1310046 (silence=2), 1310056 (piggy).
        for rid in (1310001, 1310045, 1310011, 1310010, 1310015, 1310046, 1310056):
            p301.apply_relic_acquisition(s, rid, frozenset())
        s['other_items'].append(1200003)
        s['mechanisms']['1200003'] = {
            'acquisition': 1, 'remaining': 2,
            'contribution': {'15': 20, '16': 20, '17': 20}, 'missing': [],
        }
        s['next_mechanism'] = 2
        for k in (15, 16, 17):
            s['attrs'][k] += 20
        rt._restore_configured_technology_effects(run['active'], s)

        # Team HP: hero 1001 injured (5000), hero 1002 near-full (9500), hero 1003 dead (0 - must NOT revive!)
        s['heroes'][0]['hp_ratio'] = 5000
        s['heroes'][1]['hp_ratio'] = 9500
        s['heroes'][2]['hp_ratio'] = 0
        s['attrs'][4] = 0
        gold_before = s['attrs'][6]
        max_hp_before = s['attrs'][23]
        self.assertEqual(s['effect_runtime']['silence_remaining'], 2)

        dom1 = rt.configured_exemption_drop_domain(s, 102, branch='program', quality=1)
        p1 = dom1['candidates'][:dom1['count']]
        s1, eff1, f1 = rt.enter_configured_exempt_room(s, 102, {'branch': 'program', 'quality': 1}, p1, 15)
        self._preflight(f1)
        # Normal base 40 * 1.3 * 1.5 = 78 gold
        self.assertEqual(eff1['battle_gold'], 78)
        self.assertEqual(s1['attrs'][6] - gold_before, 78)
        # Heal: 10201 (+20) + 10202 (+20 in 10699 prereq closure) + 1310011 (+100) = 140 permille -> +1400 on living only!
        self.assertEqual(s['attrs'][18], 140)
        self.assertEqual([h['hp_ratio'] for h in s1['heroes']], [6400, 10000, 0])
        self.assertEqual(s1['attrs'][23], max_hp_before)  # 1310010 MUST NOT invent maxHP without real HP report!
        self.assertEqual(s1['attrs'][4], 1)      # 1310015 refilled +1 revive via e:save:run:map:node receipt!
        self.assertEqual(eff1['receipt_key'], f"e:{s['save_id']}:{s['run_id']}:{s['map_id']}:102")
        self.assertIn(eff1['receipt_key'], s1['effect_runtime']['victory_receipts'])
        # 1200003 consumed once (2 -> 1); 1310046 silence UNTOUCHED (2); 1310056 piggy UNTOUCHED (400 in attrs[32])!
        self.assertEqual(s1['mechanisms']['1200003']['remaining'], 1)
        self.assertEqual(s1['effect_runtime']['silence_remaining'], 2)
        self.assertIn(1310056, s1['other_items'])
        self.assertEqual(s1['attrs'][32], 400)
        self.assertEqual(next(n for n in s1['nodes'] if n['node_id'] == 102)['param'], 4101102)

        fd1 = rt.configured_followup_reward_domain(s1, s1['pending']['revision'], p1[0], frozenset())
        fp1 = fd1['candidates'][:fd1['count']]
        s1_mid, _, _ = rt.claim_configured_reward(
            s1, s1['pending']['revision'], p1[0], frozenset(), followup_choices=fp1,
        )
        s1_done, _, _ = rt.claim_configured_reward(s1_mid, s1_mid['pending']['revision'], fp1[0], frozenset())
        # Apply 1320004 (-300/1000 rate on attrs[18]=140 -> 98) + 1310022 (no gold)!
        s1_done['attrs'][4] = 0
        ev.apply_any_relic_acquisition(s1_done, 1320004, frozenset())
        rt._restore_configured_technology_effects(run['active'], s1_done)
        self.assertEqual(s1_done['attrs'][18], 98)
        p301.apply_relic_acquisition(s1_done, 1310022, frozenset())
        rt._restore_configured_technology_effects(run['active'], s1_done)

        dom2 = rt.configured_exemption_drop_domain(s1_done, 203, branch='relic')
        p2 = dom2['candidates'][:dom2['count']]
        s2, eff2, f2 = rt.enter_configured_exempt_room(s1_done, 203, {'branch': 'relic'}, p2, 15)
        d2 = self._preflight(f2)
        self.assertEqual(eff2['battle_gold'], 0)  # 1310022 blocks positive gold
        self.assertEqual([h['hp_ratio'] for h in s2['heroes']], [7380, 10000, 0])  # +98*10=+980 on living 6400->7380
        self.assertEqual(s2['attrs'][4], 1)      # 1310015 works again on distinct node receipt
        self.assertNotIn(1200003, s2['other_items'])
        self.assertEqual(_find_cmd(d2, 88021)[0]['item_list'], [{'opt': 2, 'other_list': [1200003]}])
        self.assertEqual(s2['effect_runtime']['silence_remaining'], 2)  # STILL untouched by exempt!
        fd2 = rt.configured_followup_reward_domain(s2, s2['pending']['revision'], p2[0], frozenset())
        fp2 = fd2['candidates'][:fd2['count']]
        s2_mid, _, _ = rt.claim_configured_reward(
            s2, s2['pending']['revision'], p2[0], frozenset(), followup_choices=fp2,
        )
        s2_done, _, _ = rt.claim_configured_reward(s2_mid, s2_mid['pending']['revision'], fp2[0], frozenset())

        # On 3rd real elite battle (302): verify 1310046 swaps & decrements ONLY on real win, and 1310056 stays intact on col 3!
        sel3 = rt.select_battle_node(s2_done, 302)
        self.assertEqual(next(n for n in sel3['nodes'] if n['node_id'] == 302)['param'], 4101101)
        b3, i3 = rt.prepare_battle(sel3, battle_type=78, destination=302, battle_times=1, bid=55302, attempt=sel3['next_attempt'])
        w3, _ew3, fw3 = rt.apply_battle_result(b3, i3, 1, None)
        self._preflight(fw3)
        self.assertEqual(w3['effect_runtime']['silence_remaining'], 2)
        dom3 = rt.configured_primary_drop_domain(w3, branch='program', quality=2)
        rew3 = rt.prepare_configured_battle_reward(w3, {'branch': 'program', 'quality': 2}, dom3['candidates'][:3], 15)
        self.assertEqual(rew3['effect_runtime']['silence_remaining'], 1)
        self.assertEqual(rew3['attrs'][28], 0)
        self.assertIn(1310056, rew3['other_items'])

        # Negative heal_permille (< 0) with 1320004 & exempt returns 0 heal without crashing.
        _m_neg, r_neg = self._start_run(unlocked=cfg_t._tech_closure((10699,)))
        sn = r_neg['active']
        ev.apply_any_relic_acquisition(sn, 1320004, frozenset())
        rt._restore_configured_technology_effects(r_neg['active'], sn)
        sn['attrs'][18] = -50
        sn['heroes'][0]['hp_ratio'] = 4000
        d_neg = rt.configured_exemption_drop_domain(sn, 102, branch='relic')
        sn_ex, eff_neg, fn = rt.enter_configured_exempt_room(sn, 102, {'branch': 'relic'}, d_neg['candidates'][:3], 15)
        self._preflight(fn)
        self.assertEqual(eff_neg['healed_ratios'], [])
        self.assertEqual(sn_ex['heroes'][0]['hp_ratio'], 4000)

    def test_guards_tampering_cross_floor_unhashable_and_cold_json_equivalence(self):
        # 1) Non-10699 configured run and default run reject exemption + cannot carry exempted_nodes
        _m_no, run_no = self._start_run(unlocked=cfg_t._tech_closure((10399,)))
        s_no = deepcopy(run_no['active'])
        with self.assertRaisesRegex(ValueError, 'rogue-exempt-unsupported'):
            rt.configured_exemption_drop_domain(s_no, 102, branch='relic')
        with self.assertRaisesRegex(ValueError, 'rogue-exempt-unsupported'):
            rt.enter_configured_exempt_room(s_no, 102, {'branch': 'relic'}, [], 15)
        bad_no = deepcopy(s_no)
        bad_no['exempted_nodes'] = []
        self.assertFalse(rt._basic_state_valid(bad_no))
        bad_no2 = deepcopy(s_no)
        bad_no2['attrs'][28] = 1
        self.assertFalse(rt._basic_state_valid(bad_no2))

        _m_def, run_def = rt.start_default_run(
            {'_next_run': 21, 'active': None, 'unlocked_tech': [], 'single_cast_max': 0},
            nat_t._SAVE_ID, [{'hero_id': 1001, 'temp_id': 0}], set(nat_t._OWNED_HEROES),
            _make_b2_floor_graph(floor=1), started_at=1700001000,
        ), None
        with self.assertRaisesRegex(ValueError, 'rogue-exempt-unsupported'):
            rt.enter_configured_exempt_room(_m_def['active'], 102, {'branch': 'relic'}, [], 15)

        # 2) Valid 10699 run: cold JSON equivalence + cross-floor receipt isolation + tampering rejections
        _m, run = self._start_run()
        s = run['active']
        dom1 = rt.configured_exemption_drop_domain(s, 102, branch='relic')
        p1 = dom1['candidates'][:3]
        s1, _, f1 = rt.enter_configured_exempt_room(s, 102, {'branch': 'relic'}, p1, 15)
        self._preflight(f1)

        # Cold roundtrip equivalence while pending is active
        cold1 = nat_t._json_cold_roundtrip(s1)
        self.assertEqual(rt.initialization_notifications({'active': s1}),
                         rt.initialization_notifications({'active': cold1}))
        fd1 = rt.configured_followup_reward_domain(s1, s1['pending']['revision'], p1[0], frozenset())
        follow1 = fd1['candidates'][:fd1['count']]
        c_live, _, f_live = rt.claim_configured_reward(
            s1, s1['pending']['revision'], p1[0], frozenset(), followup_choices=follow1,
        )
        c_cold, _, f_cold = rt.claim_configured_reward(
            cold1, cold1['pending']['revision'], p1[0], frozenset(), followup_choices=follow1,
        )
        self.assertEqual(f_live, f_cold)
        self.assertEqual(c_live['exempted_nodes'], c_cold['exempted_nodes'])

        # Forged state mutations all fail closed
        for mutator in (
            lambda st: st.__setitem__('attrs', {**st['attrs'], 28: 2}),               # quota mismatch (len 1 + 2 != 2)
            lambda st: st['exempted_nodes'][0].__setitem__('save_id', 'other-save'),  # cross-save
            lambda st: st['exempted_nodes'][0].__setitem__('run_id', st['run_id'] + 9),
            lambda st: st['exempted_nodes'][0].__setitem__('floor', 2),               # future floor receipt
            lambda st: st['exempted_nodes'][0].__setitem__('map_id', 99),             # future map_id
            lambda st: st['exempted_nodes'][0].__setitem__('hidden', True),
            lambda st: st['exempted_nodes'][0].__setitem__('before_quota', 1),        # wrong before_quota
            lambda st: st['exempted_nodes'][0].__setitem__('node_id', [102]),         # unhashable!
            lambda st: st['exempted_nodes'][0].__setitem__('original_stage', True),   # bool!
            lambda st: st['nodes'][0].__setitem__('param', 0),                        # mutated private param=0!
            lambda st: st['nodes'][0].__setitem__('param', 4101101),                  # APC fallback overwritten!
        ):
            bad = deepcopy(s1)
            mutator(bad)
            snap_bad = deepcopy(bad)
            self.assertFalse(rt._basic_state_valid(bad))
            self.assertEqual(bad, snap_bad)

        # Tampered relic_1310017 injected into exempt elite receipt fails closed!
        s1_done, _, _ = rt.claim_configured_reward(c_live, c_live['pending']['revision'], follow1[0], frozenset())
        ev.apply_any_relic_acquisition(s1_done, 1310017, frozenset())
        rt._restore_configured_technology_effects(run['active'], s1_done)
        dom2 = rt.configured_exemption_drop_domain(s1_done, 203, branch='program', quality=2)
        s2, _, _ = rt.enter_configured_exempt_room(s1_done, 203, {'branch': 'program', 'quality': 2}, dom2['candidates'][:3], 15)
        bad_1310017 = deepcopy(s2)
        bad_1310017['pending']['queue'] = [
            rt._make_deferred_reward_entry(bad_1310017, 'relic', 1, 'relic_1310017', bad_1310017['pending']['revision'], 15)
        ]
        self.assertFalse(rt._configured_queue_valid(bad_1310017['pending']['queue'], bad_1310017, bad_1310017['pending']))
        with self.assertRaises(ValueError):
            rt.validate_pending(bad_1310017)

        # Unhashable / bool / invalid inputs reject with ValueError (never TypeError) and zero mutation!
        snap_before = deepcopy(s)
        bad_calls = [
            lambda: rt.configured_exemption_drop_domain(s, 102, branch=['relic']),
            lambda: rt.configured_exemption_drop_domain(s, 102, branch='program', quality=True),
            lambda: rt.configured_exemption_drop_domain(s, 102, branch='program', quality=None),
            lambda: rt.configured_exemption_drop_domain(s, 102, branch='relic', quality=['bad']),
            lambda: rt.enter_configured_exempt_room(s, 102, ['relic'], p1, 15),
            lambda: rt.enter_configured_exempt_room(s, 102, {'branch': ['relic']}, p1, 15),
            lambda: rt.enter_configured_exempt_room(s, 102, {'branch': 'relic'}, [True, p1[0], p1[1]], 15),
            lambda: rt.enter_configured_exempt_room(s, 102, {'branch': 'relic'}, [[p1[0]], p1[1], p1[2]], 15),
            lambda: rt.enter_configured_exempt_room(s, 102, {'branch': 'relic'}, p1, True),
            lambda: rt.enter_configured_exempt_room(s, 102, {'branch': 'relic'}, p1, 15, deferred_head_choices=[p1[0]]),
            lambda: rt.enter_configured_exempt_room(s, 102, {'branch': 'relic'}, p1, 15, finish_intent={'upgrade_target': 1410001}),
            lambda: p301.apply_battle_victory_effects(s, 'e:test', has_hp_report=False, healed_ratios=[], real_battle=1),
        ]
        for fn in bad_calls:
            with self.assertRaises(ValueError):
                fn()
        self.assertEqual(s, snap_before)

        # Cross-floor check via genuine advance_floor: Floor 1 receipt on node_id=102 CANNOT leak to Floor 2 node_id=102!
        f1_walk = _make_b2_floor_graph(floor=1, overrides={
            302: {'node_type': 5, 'param': 0},
            403: {'node_type': 5, 'param': 0},
            502: {'node_type': 5, 'param': 0},
            603: {'node_type': 5, 'param': 0},
        })
        _m_fl, r_fl = self._start_run(floor_graph=f1_walk)
        sf = r_fl['active']
        # Consume quota #1 on col 1 (102) and quota #2 on col 2 (203), claiming primary + tech_10399 each time.
        for nid in (102, 203):
            df = rt.configured_exemption_drop_domain(sf, nid, branch='relic')
            pk = df['candidates'][:df['count']]
            sf, _, _ = rt.enter_configured_exempt_room(sf, nid, {'branch': 'relic'}, pk, 10)
            dff = rt.configured_followup_reward_domain(sf, sf['pending']['revision'], pk[0], frozenset())
            fpk = dff['candidates'][:dff['count']]
            sf, _, _ = rt.claim_configured_reward(sf, sf['pending']['revision'], pk[0], frozenset(), followup_choices=fpk)
            sf, _, _ = rt.claim_configured_reward(sf, sf['pending']['revision'], fpk[0], frozenset())
        for shop_nid in (302, 403, 502, 603):
            owned_p = {t['id'] for t in sf['treasures']}
            owned_r = set(sf['other_items'])
            sp = [i for i in rt.SHOP['treasures'] if i not in owned_p][:4]
            sr = [i for i in rt.SHOP['relics'] if i not in owned_r][:4]
            sf = rt.open_basic_shop(sf, shop_nid, sp + sr, 10, frozenset())
            sf = rt.leave_basic_shop(sf, sf['pending']['revision'], 0, collection=frozenset())
        # Boss 703 (col 7) -> advance_floor to Floor 2!
        b7 = rt.select_battle_node(sf, 703)
        b7p, b7i = rt.prepare_battle(b7, battle_type=78, destination=703, battle_times=1, bid=55703, attempt=b7['next_attempt'])
        b7w, _, _ = rt.apply_battle_result(b7p, b7i, 1, None)
        d7 = rt.configured_primary_drop_domain(b7w, branch='program', quality=3)
        r7 = rt.prepare_configured_battle_reward(b7w, {'branch': 'program', 'quality': 3}, d7['candidates'][:3], 10)
        d7f = rt.configured_followup_reward_domain(r7, r7['pending']['revision'], d7['candidates'][0], frozenset())
        r7, _, _ = rt.claim_configured_reward(
            r7, r7['pending']['revision'], d7['candidates'][0], frozenset(),
            followup_choices=d7f['candidates'][:d7f['count']],
        )
        r7, _, _ = rt.claim_configured_reward(r7, r7['pending']['revision'], d7f['candidates'][0], frozenset())
        sf2 = rt.advance_floor(r7, _make_b2_floor_graph(floor=2))
        cold_sf2 = nat_t._json_cold_roundtrip(sf2)
        self.assertEqual((sf2['floor'], sf2['map_id'], sf2['attrs'][28], len(sf2['exempted_nodes'])), (2, 2, 0, 2))
        self.assertTrue(rt._basic_state_valid(cold_sf2))
        self.assertFalse(rt._node_is_exempted_on_current_map(cold_sf2, 102))
        wire_f2 = _node_param_map(_find_cmd(self._preflight(rt.initialization_notifications({'active': cold_sf2})), 88001)[0]['map_info'])
        self.assertEqual(wire_f2[102], 4102102)
        b_f2 = rt.select_battle_node(cold_sf2, 102)
        b_f2p, _ = rt.prepare_battle(b_f2, battle_type=78, destination=102, battle_times=1, bid=55102, attempt=b_f2['next_attempt'])
        self.assertEqual(b_f2p['battle_attempt']['stage'], 4102102)

    def test_full_28_node_configured_route_4x4_shop_and_11103_plus_1310022(self):
        # End-to-end unpatched full 28-node run:
        # Room 1: 102 exempt normal (pick sub_type=1 rare=1 program + 10399 rare=1 program)
        # Room 2: 203 exempt elite (primary + 2nd tech_10399 program)
        # Room 3: 302 real elite (after quota==0)
        # Room 4: 403 surprise (40010)
        # Room 5: 502 shop with 4 program + 4 relic slots (10503 + 10803) AND 5th completed room triggers 11103 (rare1->2)!
        _meta, run = self._start_run(unlocked=ALL_28_TECH)
        s = run['active']
        d1 = rt.configured_exemption_drop_domain(s, 102, branch='program', quality=1)
        rare1_prog = next(iid for iid in d1['candidates'] if rt._treasure_rarity(iid) == 1)
        picks1 = [rare1_prog] + [i for i in d1['candidates'] if i != rare1_prog][:d1['count'] - 1]
        s1, _, f1 = rt.enter_configured_exempt_room(s, 102, {'branch': 'program', 'quality': 1}, picks1, 15)
        self._preflight(f1)
        fd1 = rt.configured_followup_reward_domain(s1, s1['pending']['revision'], rare1_prog, frozenset())
        fp1 = fd1['candidates'][:fd1['count']]
        s1m, _, _ = rt.claim_configured_reward(s1, s1['pending']['revision'], rare1_prog, frozenset(), followup_choices=fp1)
        s1d, _, _ = rt.claim_configured_reward(s1m, s1m['pending']['revision'], fp1[0], frozenset())
        self.assertEqual(s1d['room_passed_count'], 1)
        self.assertEqual(next(t['rare'] for t in s1d['treasures'] if t['id'] == rare1_prog), 1)

        # Room 2: 203 exempt elite (consumes 2nd quota + triggers 2nd tech_10399 deferred window)
        d2 = rt.configured_exemption_drop_domain(s1d, 203, branch='relic')
        p2 = d2['candidates'][:d2['count']]
        s2, _, _ = rt.enter_configured_exempt_room(s1d, 203, {'branch': 'relic'}, p2, 15)
        fd2 = rt.configured_followup_reward_domain(s2, s2['pending']['revision'], p2[0], frozenset())
        fp2 = fd2['candidates'][:fd2['count']]
        s2m, _, _ = rt.claim_configured_reward(s2, s2['pending']['revision'], p2[0], frozenset(), followup_choices=fp2)
        s2d, _, _ = rt.claim_configured_reward(s2m, s2m['pending']['revision'], fp2[0], frozenset())
        self.assertEqual(s2d['room_passed_count'], 2)

        # Room 3: 302 real elite battle (after quota==0)
        b3s = rt.select_battle_node(s2d, 302)
        b3p, b3i = rt.prepare_battle(b3s, battle_type=78, destination=302, battle_times=1, bid=58302, attempt=b3s['next_attempt'])
        b3w, _, _ = rt.apply_battle_result(b3p, b3i, 1, None)
        d3 = rt.configured_primary_drop_domain(b3w, branch='program', quality=2)
        r3 = rt.prepare_configured_battle_reward(b3w, {'branch': 'program', 'quality': 2}, d3['candidates'][:d3['count']], 15)
        s3d, _, _ = rt.claim_configured_reward(r3, r3['pending']['revision'], d3['candidates'][0], frozenset())
        self.assertEqual(s3d['room_passed_count'], 3)

        # Room 4: 403 surprise room
        s4, _, f4 = rt.open_surprise_room(s3d, 403)
        self._preflight(f4)
        s4d, _, f4f = rt.finish_surprise_room(s4, 15)
        self._preflight(f4f)
        self.assertEqual(s4d['room_passed_count'], 4)

        # Room 5: 502 shop (4+4 slots from 10503+10803) and 5th completed room triggers 11103 (rare 1 -> 2)!
        owned_progs = {t['id'] for t in s4d['treasures']}
        owned_rels = set(s4d['other_items'])
        shop_progs = [i for i in rt.SHOP['treasures'] if i not in owned_progs][:4]
        shop_rels = [i for i in rt.SHOP['relics'] if i not in owned_rels][:4]
        self.assertEqual((len(shop_progs), len(shop_rels)), (4, 4))
        s5 = rt.open_basic_shop(s4d, 502, shop_progs + shop_rels, 15, frozenset())
        self._preflight(rt.shop_open_notifications(s5, before=s4d))
        init5 = self._preflight(rt.initialization_notifications({'active': s5}))
        shop88027 = _find_cmd(init5, 88027)[0]
        self.assertEqual(len(shop88027['shop_info']['param_list']), 8)  # 4 programs (10503) + 4 relics (10803)!
        s5_done = rt.leave_basic_shop(s5, s5['pending']['revision'], 0, collection=frozenset())
        d5l = self._preflight(rt.shop_leave_notifications(s5_done, before=s5))
        self.assertEqual(s5_done['room_passed_count'], 5)
        # 5th completed room triggers real 11103 upgrade (rare 1 -> 2), projected in 88001 treasure_list!
        self.assertEqual(next(t['rare'] for t in s5_done['treasures'] if t['id'] == rare1_prog), 2)
        tlist = _find_cmd(d5l, 88001)[0]['treasure_list']
        self.assertEqual(next(t['rare'] for t in tlist if t['id'] == rare1_prog), 2)


if __name__ == '__main__':
    unittest.main()
