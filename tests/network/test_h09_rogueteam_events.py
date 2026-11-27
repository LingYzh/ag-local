"""Package #2 tests: static event/condition data, 37 choice events, 1200002, 40010/40020, 50010..50013, 60010, pool302, cross-run context, and real Codec preflight."""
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


def _base_metadata():
    return {
        '_next_run': 10,
        'active': None,
        'unlocked_tech': [],
        'single_cast_max': 0,
    }


def _zero_cross_run_context(save_id=_SAVE_ID):
    return {
        'save_id': save_id,
        'difficulty_clears': {},
        'ending_clears': {},
        'unlocked_tech': [],
        'tutorial_completed': False,
    }


def _floor_choices(floor, *, col3_node=None, col4_node=None, col5_node=None):
    """Build valid 14-node floor choices matching FLOOR_LAYOUT and FLOOR_ROOMS."""
    boss_param = rt.FLOOR_ROOMS['4003' if floor == 3 else f'{3000 + floor}']['params'][0]
    norm_param = rt.FLOOR_ROOMS[f'{1000 + floor}']['params'][0]
    elite_param = rt.FLOOR_ROOMS[f'{2000 + floor}']['params'][0]
    ev_param = rt.FLOOR_ROOMS[f'{7000 + floor}']['params'][0]
    sup_param = rt.FLOOR_ROOMS[f'{9000 + floor}']['params'][0]
    rest_param = rt.FLOOR_ROOMS['6001']['params'][0]
    out = []
    for col, rows in enumerate(rt.FLOOR_LAYOUT, 1):
        for row in rows:
            if col == 1:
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
            elif col == 3 and col3_node is not None and row == 2:
                out.append(dict(col3_node))
            elif col == 4 and col4_node is not None and row == 1:
                out.append(dict(col4_node))
            elif col == 5 and col5_node is not None and row == 2:
                out.append(dict(col5_node))
            elif col == 3:
                out.append({'node_type': 7, 'param': ev_param})
            elif col == 4:
                out.append({'node_type': 9, 'param': sup_param})
            elif col == 5:
                out.append({'node_type': 6, 'param': rest_param})
            else:
                out.append({'node_type': 7, 'param': ev_param})
    return out


def _start_run(floor_choices):
    meta = _base_metadata()
    intent = rt.floor_intent(1, floor_choices)
    run_meta = rt.start_default_run(
        meta,
        _SAVE_ID,
        [{'hero_id': 1001, 'temp_id': 0}, {'hero_id': 1002, 'temp_id': 0}],
        _OWNED_HEROES,
        intent,
        started_at=1700000000,
    )
    return run_meta['active']


def _unowned_treasures_by_tier(state, exact_sub_type, count):
    owned = {t['id'] for t in state['treasures']}
    pool = [
        int(k) for k, v in sorted(rt.ITEMS.items(), key=lambda kv: int(kv[0]))
        if v['type'] == 4 and v['sub_type'] == exact_sub_type and int(k) not in owned
    ]
    return pool[:count]


def _win_battle(state, target_node_id, *, bid=5001, hp_report=None):
    node = next(n for n in state['nodes'] if n['node_id'] == target_node_id)
    if state.get('node_id') != target_node_id:
        s1 = rt.select_battle_node(state, target_node_id)
    else:
        s1 = state
    s2, identity = rt.prepare_battle(
        s1,
        battle_type=78,
        destination=target_node_id,
        battle_times=1,
        bid=bid,
        attempt=s1['next_attempt'],
    )
    assert node['param'] == identity['stage']
    s3, _evidence, notifs = rt.apply_battle_result(s2, identity, 1, hp_report or {})
    return s3, notifs


def _floor3_ready_for_603(base_state):
    s = deepcopy(base_state)
    s['floor'] = 3
    s['nodes'] = rt.floor_intent(3, _floor_choices(3))['nodes']
    path_done = {102, 201, 302, 401, 502}
    for n in s['nodes']:
        if n['node_id'] in path_done:
            n['state'] = 3
        elif n['node_id'] == 603:
            n['state'] = 0
        else:
            n['state'] = 2
    s['node_id'] = 0
    s['room_passed_count'] = 5
    return s


def _json_cold_roundtrip(state):
    raw = json.dumps(state, ensure_ascii=True, allow_nan=False, separators=(',', ':'))
    loaded = json.loads(raw)
    if isinstance(loaded.get('attrs'), dict):
        loaded['attrs'] = {int(k): v for k, v in loaded['attrs'].items()}
    return loaded


def _run_choice_option_to_idle(codec, state, rev, opt_id, *, rng=None, cross_run_context=None):
    """Drive a single choice option (including jump chains & event battles) to node completion."""
    seq = 1
    rng = rng or random.Random(12345)
    intent = ev.build_event_intent(state, opt_id, rng=rng)
    cur, _eff, frames = rt.choose_choice_event(
        state, rev, opt_id,
        event_intent=intent, cross_run_context=cross_run_context,
        finish_gain=12 if (
            opt_id not in ed.EVENT_BATTLE_OPTIONS and
            ev.effective_jump_event_id(opt_id) == 0 and
            not (state.get('pending') or {}).get('queue') and
            state['attrs'][1] + rt._effective_step_gain(state, 12) < state['attrs'][20]
        ) else None,
        mechanism_choices=(
            [1200001, 1200002, 1200003]
            if (opt_id not in ed.EVENT_BATTLE_OPTIONS and
                ev.effective_jump_event_id(opt_id) == 0 and
                not (state.get('pending') or {}).get('queue') and
                state['attrs'][1] + rt._effective_step_gain(state, 12) >= state['attrs'][20])
            else None
        ),
    )
    rt.preflight_frames(codec, frames, seq)
    seq += len(frames)

    steps = 0
    while cur.get('pending') is not None:
        steps += 1
        assert steps <= 25
        pend = cur['pending']
        if pend['kind'] == 'battle':
            win_s, notifs = _win_battle(cur, cur['node_id'], bid=7000 + steps)
            rt.preflight_frames(codec, notifs, seq)
            seq += len(notifs)
            bp = pend['payload']
            if bp['reward_mode'] == 'program':
                drop_cnt = max(1, win_s['attrs'].get(10, 3))
                choices = _unowned_treasures_by_tier(win_s, 1, drop_cnt)
                cur, _e, b_frames = rt.resolve_event_battle(
                    win_s, choices=choices, finish_gain=12, cross_run_context=cross_run_context,
                )
                rt.preflight_frames(codec, b_frames, seq)
                seq += len(b_frames)
                cur, _c_eff, c_frames = rt.claim_battle_treasure(
                    cur, cur['pending']['revision'], choices[0], frozenset(),
                )
                rt.preflight_frames(codec, c_frames, seq)
                seq += len(c_frames)
            elif bp['resume_event_id'] > 0 or pend['queue']:
                cur, _e, b_frames = rt.resolve_event_battle(
                    win_s, cross_run_context=cross_run_context,
                )
                rt.preflight_frames(codec, b_frames, seq)
                seq += len(b_frames)
            else:
                hits_thr = win_s['attrs'][1] + rt._effective_step_gain(win_s, 12) >= win_s['attrs'][20]
                cur, _e, b_frames = rt.resolve_event_battle(
                    win_s, finish_gain=12,
                    mechanism_choices=[1200001, 1200002, 1200003] if hits_thr else None,
                    cross_run_context=cross_run_context,
                )
                rt.preflight_frames(codec, b_frames, seq)
                seq += len(b_frames)
        elif pend['kind'] == 'mechanism':
            pick = pend['payload']['candidates'][0]
            cur, _m_eff, m_frames = rt.claim_threshold_mechanism(cur, pend['revision'], pick, frozenset())
            rt.preflight_frames(codec, m_frames, seq)
            seq += len(m_frames)
        elif pend['kind'] == 'event':
            opts = pend['payload']['options']
            if not opts:
                if pend['queue']:
                    cur, _e, f2 = rt.choose_choice_event(cur, pend['revision'], 0, cross_run_context=cross_run_context)
                else:
                    hits_thr = cur['attrs'][1] + rt._effective_step_gain(cur, 12) >= cur['attrs'][20]
                    cur, _e, f2 = rt.choose_choice_event(
                        cur, pend['revision'], 0,
                        finish_gain=12,
                        mechanism_choices=[1200001, 1200002, 1200003] if hits_thr else None,
                        cross_run_context=cross_run_context,
                    )
                rt.preflight_frames(codec, f2, seq)
                seq += len(f2)
            else:
                # Pick first legally selectable follow-up option without missing effect/jump
                chosen = None
                for cand in opts:
                    if ev.evaluate_option(cur, cand, cross_run_context=cross_run_context) is not True:
                        continue
                    try:
                        ev.validate_option_semantics(cand)
                    except ValueError:
                        continue
                    chosen = cand
                    break
                assert chosen is not None, f'no valid follow-up option in {pend}'
                sub_intent = ev.build_event_intent(cur, chosen, rng=rng)
                need_finish = (
                    chosen not in ed.EVENT_BATTLE_OPTIONS and
                    ev.effective_jump_event_id(chosen) == 0 and
                    not pend['queue']
                )
                hits_thr = need_finish and cur['attrs'][1] + rt._effective_step_gain(cur, 12) >= cur['attrs'][20]
                cur, _e, f2 = rt.choose_choice_event(
                    cur, pend['revision'], chosen,
                    event_intent=sub_intent, cross_run_context=cross_run_context,
                    finish_gain=12 if need_finish else None,
                    mechanism_choices=[1200001, 1200002, 1200003] if hits_thr else None,
                )
                rt.preflight_frames(codec, f2, seq)
                seq += len(f2)
        else:
            raise AssertionError(f'unexpected pending kind: {pend}')
    return cur


class RogueEventsPackage2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(_SCHEMA_PATH, 'rb') as fh:
            raw = fh.read()
        cls.codec = Codec(raw, hashlib.sha256(raw).hexdigest())

    def test_natural_event_followup_1200002_event_battle_and_reward_chain(self):
        """Pure natural route (no raw state tampering): battles -> threshold 1200002 -> event battle reward -> extra queued event battle resume -> node completion."""
        choices2 = _floor_choices(
            1,
            col3_node={'node_type': 9, 'param': 40010},
            col4_node={'node_type': 1, 'param': rt.FLOOR_ROOMS['1001']['params'][0]},
            col5_node={'node_type': 7, 'param': 30070},
        )
        seq = 1
        s = _start_run(choices2)
        rt.preflight_frames(self.codec, rt.initialization_notifications({'active': s}), seq)
        # Col 1 (102): +15 -> attrs[1] = 15, room_passed = 1
        w, _ = _win_battle(s, 102, bid=201)
        t = _unowned_treasures_by_tier(w, 1, 3)
        r = rt.prepare_battle_treasure_reward(w, t, 15, frozenset())
        s, _, _ = rt.claim_battle_treasure(r, r['pending']['revision'], t[0], frozenset())
        self.assertEqual(s['attrs'][1], 15)
        self.assertEqual(s['room_passed_count'], 1)

        # Col 2 (201 elite): +15 -> attrs[1] = 30, room_passed = 2
        w, _ = _win_battle(s, 201, bid=202)
        t = _unowned_treasures_by_tier(w, 2, 3)
        r = rt.prepare_battle_treasure_reward(w, t, 15, frozenset())
        s, _, _ = rt.claim_battle_treasure(r, r['pending']['revision'], t[0], frozenset())
        self.assertEqual(s['attrs'][1], 30)

        # Col 3 (302 surprise 40010 -> 400101 gives +50 attr 1 -> 80, finish gain 10 -> 90)
        s, _, f = rt.open_surprise_event(s, 302)
        rt.preflight_frames(self.codec, f, seq)
        s, _, f = rt.choose_surprise_event(s, s['pending']['revision'], 400101)
        rt.preflight_frames(self.codec, f, seq)
        s, _, f = rt.choose_surprise_event(s, s['pending']['revision'], 0, finish_gain=10)
        rt.preflight_frames(self.codec, f, seq)
        self.assertEqual(s['attrs'][1], 90)

        # Col 4 (401 normal battle): finish gain 12 -> 90 + 12 = 102 >= 100 threshold -> mechanism popup -> choose 1200002!
        w, _ = _win_battle(s, 401, bid=203)
        t = _unowned_treasures_by_tier(w, 1, 3)
        r = rt.prepare_battle_treasure_reward(w, t, 12, frozenset())
        s, _, f = rt.claim_battle_treasure(
            r, r['pending']['revision'], t[0], frozenset(),
            mechanism_choices=[1200001, 1200002, 1200003],
        )
        rt.preflight_frames(self.codec, f, seq)
        self.assertEqual(s['pending']['kind'], 'mechanism')
        s, _, f = rt.claim_threshold_mechanism(s, s['pending']['revision'], 1200002, frozenset())
        rt.preflight_frames(self.codec, f, seq)
        self.assertIn(1200002, s['other_items'])
        self.assertEqual(s['room_passed_count'], 4)

        # Col 5 (502 choice event 30070) WITH 1200002 queuing 30080 (another event-battle chain!):
        # Note 30070 -> 300701 (battle, force_relic reward) -> battle win -> reward treasure -> promotes 30080 ->
        # 300801 -> 30081 -> 300811 -> 30082 -> 300821 -> 30083 -> 300831 -> 30084 -> 300841 (battle, resumes 30085!) ->
        # battle win -> 30085 -> 300851 (pool302 relic!) -> 30086 ([]) -> opt 0 finishes ONCE!
        s, open_eff, f = rt.open_choice_event(s, 502, extra_event=30080)
        rt.preflight_frames(self.codec, f, seq)
        self.assertEqual(open_eff['event_id'], 30070)
        self.assertNotIn(1200002, s['other_items'])
        self.assertEqual(s['pending']['queue'][0]['payload']['event_id'], 30080)
        self.assertEqual(s['room_passed_count'], 4)

        # Pick 300701 -> converts node 502 param to 4101101 with kind='battle' and preserves queue [30080]
        s, _, f = rt.choose_choice_event(s, s['pending']['revision'], 300701)
        rt.preflight_frames(self.codec, f, seq)
        self.assertEqual(s['pending']['kind'], 'battle')
        self.assertEqual(s['pending']['queue'][0]['payload']['event_id'], 30080)
        n502 = next(n for n in s['nodes'] if n['node_id'] == 502)
        self.assertEqual(n502['param'], 4101101)
        self.assertEqual(n502['node_type'], 7)
        self.assertEqual(n502['state'], 1)

        # Fight & win 300701 battle cleanly
        w, notifs = _win_battle(s, 502, bid=204)
        rt.preflight_frames(self.codec, notifs, seq)
        rew_choices = _unowned_treasures_by_tier(w, 1, 3)
        s, _, f = rt.resolve_event_battle(w, choices=rew_choices, finish_gain=12)
        rt.preflight_frames(self.codec, f, seq)
        self.assertEqual(s['pending']['kind'], 'reward')
        self.assertEqual(next(n for n in s['nodes'] if n['node_id'] == 502)['param'], 30070)
        self.assertEqual(s['room_passed_count'], 4)

        # Claim treasure from 300701 -> promotes queued 30080 WITHOUT incrementing room_passed_count!
        s, _, f = rt.claim_battle_treasure(s, s['pending']['revision'], rew_choices[1], frozenset())
        rt.preflight_frames(self.codec, f, seq)
        self.assertIn(rew_choices[1], [x['id'] for x in s['treasures']])
        self.assertEqual(s['pending']['kind'], 'event')
        self.assertEqual(s['pending']['payload']['event_id'], 30080)
        self.assertEqual(s['pending']['queue'], [])
        self.assertEqual(s['room_passed_count'], 4)

        # Advance 30080 -> 300801 -> 30081 -> ... -> 300841 (event battle resuming 30085)
        for idx, oid in enumerate((300801, 300811, 300821, 300831, 300841)):
            ei = ev.build_event_intent(s, oid, rng=random.Random(10 + idx))
            s, _, f = rt.choose_choice_event(s, s['pending']['revision'], oid, event_intent=ei)
            rt.preflight_frames(self.codec, f, seq)
        self.assertEqual(s['pending']['kind'], 'battle')
        self.assertEqual(s['room_passed_count'], 4)

        w, notifs = _win_battle(s, 502, bid=205)
        rt.preflight_frames(self.codec, notifs, seq)
        s, _, f = rt.resolve_event_battle(w)
        rt.preflight_frames(self.codec, f, seq)
        self.assertEqual(s['pending']['kind'], 'event')
        self.assertEqual(s['pending']['payload']['event_id'], 30085)

        # 300851 grants a pool302 relic cleanly with fixed event_intent -> 30086 ([]) -> 0 completes node 502!
        ei = ev.build_event_intent(s, 300851, rng=random.Random(7))
        s, _, f = rt.choose_choice_event(s, s['pending']['revision'], 300851, event_intent=ei)
        rt.preflight_frames(self.codec, f, seq)
        self.assertEqual(s['pending']['payload'], {'event_id': 30086, 'options': []})
        self.assertEqual(s['room_passed_count'], 4)
        self.assertTrue(any(r in ed.POOL302_ID_SET for r in s['other_items']))

        s, _, f = rt.choose_choice_event(s, s['pending']['revision'], 0, finish_gain=12)
        rt.preflight_frames(self.codec, f, seq)
        self.assertIsNone(s['pending'])
        self.assertEqual(s['room_passed_count'], 5)
        self.assertEqual(s['node_id'], 0)
        self.assertEqual(next(n for n in s['nodes'] if n['node_id'] == 502)['state'], 3)

    def test_1200002_admits_all_37_choice_pool_candidates_and_steps_only_on_last_head(self):
        """All 37 CHOICE_EVENT_POOL events are admissible as 1200002 extras and only the final head advances step."""
        self.assertEqual(len(ed.CHOICE_EVENT_POOL), 37)
        base = _start_run(_floor_choices(1, col3_node={'node_type': 7, 'param': 10040}))
        # Advance col 1 & col 2 naturally to unlock node 302 with active 1200002
        w1, _ = _win_battle(base, 102, bid=301)
        t1 = _unowned_treasures_by_tier(w1, 1, 3)
        r1 = rt.prepare_battle_treasure_reward(w1, t1, 15, frozenset())
        s1, _, _ = rt.claim_battle_treasure(r1, r1['pending']['revision'], t1[0], frozenset())
        w2, _ = _win_battle(s1, 201, bid=302)
        t2 = _unowned_treasures_by_tier(w2, 2, 3)
        r2 = rt.prepare_battle_treasure_reward(w2, t2, 15, frozenset())
        s2, _, _ = rt.claim_battle_treasure(r2, r2['pending']['revision'], t2[0], frozenset())
        # Trigger natural threshold on node 302 wait: use 10040 (80->90) if attrs[1]=80, or test threshold directly from natural flow:
        # Use col 3=40010 (+50 -> 80+15=95) or advance 3 rooms to hit 100 -> better: test natural threshold at col 4 -> open col 5=10040!
        choices_thr = _floor_choices(
            1,
            col3_node={'node_type': 9, 'param': 40010},
            col4_node={'node_type': 1, 'param': rt.FLOOR_ROOMS['1001']['params'][0]},
            col5_node={'node_type': 7, 'param': 10040},
        )
        sn = _start_run(choices_thr)
        for nid, tier, bid, gain in ((102, 1, 401, 15), (201, 2, 402, 15)):
            wn, _ = _win_battle(sn, nid, bid=bid)
            tn = _unowned_treasures_by_tier(wn, tier, 3)
            rn = rt.prepare_battle_treasure_reward(wn, tn, gain, frozenset())
            sn, _, _ = rt.claim_battle_treasure(rn, rn['pending']['revision'], tn[0], frozenset())
        sn, _, _ = rt.open_surprise_event(sn, 302)
        sn, _, _ = rt.choose_surprise_event(sn, sn['pending']['revision'], 400101)
        sn, _, _ = rt.choose_surprise_event(sn, sn['pending']['revision'], 0, finish_gain=10)
        wn, _ = _win_battle(sn, 401, bid=403)
        tn = _unowned_treasures_by_tier(wn, 1, 3)
        rn = rt.prepare_battle_treasure_reward(wn, tn, 12, frozenset())
        sn, _, _ = rt.claim_battle_treasure(
            rn, rn['pending']['revision'], tn[0], frozenset(),
            mechanism_choices=[1200001, 1200002, 1200003],
        )
        sn, _, _ = rt.claim_threshold_mechanism(sn, sn['pending']['revision'], 1200002, frozenset())
        step_before = sn['room_passed_count']

        for extra_eid in ed.CHOICE_EVENT_POOL:
            opened, _, frames = rt.open_choice_event(sn, 502, extra_event=extra_eid)
            rt.preflight_frames(self.codec, frames, 1)
            self.assertEqual(opened['pending']['queue'][0]['payload']['event_id'], extra_eid)
            self.assertEqual(opened['room_passed_count'], step_before)
            after_opt, _, f2 = rt.choose_choice_event(opened, opened['pending']['revision'], 100402)
            rt.preflight_frames(self.codec, f2, 1)
            self.assertEqual(after_opt['room_passed_count'], step_before)
            after_opt, _, f3 = rt.choose_choice_event(after_opt, after_opt['pending']['revision'], 100421)
            rt.preflight_frames(self.codec, f3, 1)
            # Confirm 100421 (jump_event_id=0) finishes the first head and promotes extra_eid without stepping room_passed_count!
            self.assertEqual(after_opt['pending']['payload']['event_id'], extra_eid)
            self.assertEqual(after_opt['pending']['queue'], [])
            self.assertEqual(after_opt['room_passed_count'], step_before)

    def test_batch_all_37_choice_events_plus_40010_50010_60010_and_fail_closed_gaps(self):
        """Batch-traverse all determinable legal branches across all 37 choice roots, 40010/40020, 50010..50013, and 60010."""
        base = _start_run(_floor_choices(1))
        # Advance col 1 + col 2 so col 3 (node 302) is open, then adjust per-root copy only via valid node setup or natural choices
        w1, _ = _win_battle(base, 102, bid=501)
        t1 = _unowned_treasures_by_tier(w1, 1, 3)
        r1 = rt.prepare_battle_treasure_reward(w1, t1, 10, frozenset())
        s_ready, _, _ = rt.claim_battle_treasure(r1, r1['pending']['revision'], t1[0], frozenset())
        w2, _ = _win_battle(s_ready, 201, bid=502)
        t2 = _unowned_treasures_by_tier(w2, 2, 3)
        r2 = rt.prepare_battle_treasure_reward(w2, t2, 10, frozenset())
        s_col3, _, _ = rt.claim_battle_treasure(r2, r2['pending']['revision'], t2[0], frozenset())

        traversed_roots = set()
        visited_events = set()
        executed_branches = set()
        fail_closed_missing_eff = set()
        fail_closed_missing_jmp = set()

        def _prepare_branch_state(base_state, oid):
            branch_s = deepcopy(base_state)
            branch_s['attrs'][1] = 40
            branch_s['attrs'][20] = 300
            branch_s['attrs'][4] = 2
            branch_s['attrs'][5] = 5
            branch_s['attrs'][6] = 500
            branch_s['attrs'][7] = 5
            opt = ed.EVENT_OPTIONS[oid]
            status = ev.evaluate_option(branch_s, oid)
            self.assertIn(status, (True, False))
            if status is False:
                with self.assertRaises(ValueError):
                    rt.choose_choice_event(branch_s, branch_s['pending']['revision'], oid)
                for cid in opt['condition_list']:
                    c = ed.CONDITIONS[cid]
                    if c['type'] == 101 and c['params'][0] > 0:
                        camp_t = [int(k) for k in rt.ITEMS if k.startswith(f'1410{c["params"][0]}')][0]
                        branch_s['treasures'].append({'id': camp_t, 'rare': 1})
                    elif c['type'] == 107:
                        if c['params'][0] == 2 and 1320002 not in branch_s['other_items']:
                            ev.apply_any_relic_acquisition(branch_s, 1320002, frozenset(), source_type=2)
                        elif 1310003 not in branch_s['other_items']:
                            p301.apply_relic_acquisition(branch_s, 1310003, frozenset())
                    elif c['type'] == 110:
                        cur_a, max_a = c['params'][0], c['params'][1]
                        branch_s['attrs'][cur_a] = min(branch_s['attrs'].get(cur_a, 0), max(0, branch_s['attrs'].get(max_a, 1) - 1))
                    elif c['type'] == 111 and not p301.upgradeable_treasure_ids(branch_s['treasures']):
                        extra_t = _unowned_treasures_by_tier(branch_s, 1, 1)[0]
                        branch_s['treasures'].append({'id': extra_t, 'rare': 1})
            return branch_s

        def _explore_event_tree(cur_state, expected_root_step):
            pend = cur_state.get('pending')
            if not pend or pend.get('kind') != 'event':
                return
            cur_eid = pend['payload']['event_id']
            if cur_eid in visited_events:
                return
            visited_events.add(cur_eid)
            opts = pend['payload']['options']
            if not opts:
                fin, _, f_fin = rt.choose_choice_event(cur_state, pend['revision'], 0, finish_gain=12)
                rt.preflight_frames(self.codec, f_fin, 1)
                self.assertIsNone(fin['pending'])
                self.assertEqual(fin['room_passed_count'], expected_root_step + 1)
                return

            for oid in opts:
                branch_s = _prepare_branch_state(cur_state, oid)
                opt = ed.EVENT_OPTIONS[oid]
                has_miss_eff = any(e not in ed.EFFECTS for e in opt['effect_ids'])
                jmp = ev.effective_jump_event_id(oid)
                has_miss_jmp = jmp != 0 and jmp not in ed.EVENTS
                if has_miss_jmp:
                    before_snap = deepcopy(branch_s)
                    with self.assertRaisesRegex(ValueError, 'rogue-event-jump-missing'):
                        rt.choose_choice_event(branch_s, branch_s['pending']['revision'], oid)
                    self.assertEqual(branch_s, before_snap)
                    fail_closed_missing_jmp.add(oid)
                    continue

                if has_miss_eff:
                    before_snap = deepcopy(branch_s)
                    try:
                        ev.validate_option_semantics(oid)
                    except ValueError as exc:
                        if not str(exc).startswith('rogue-event-effect-missing:'):
                            raise
                        with self.assertRaisesRegex(ValueError, 'rogue-event-effect-missing'):
                            rt.choose_choice_event(branch_s, branch_s['pending']['revision'], oid)
                        self.assertEqual(branch_s, before_snap)
                        fail_closed_missing_eff.add(oid)
                        continue

                is_immediate_finish = (oid not in ed.EVENT_BATTLE_OPTIONS and jmp == 0 and not pend['queue'])
                ei = ev.build_event_intent(branch_s, oid, rng=random.Random(1000 + oid))
                nxt, _, frames = rt.choose_choice_event(
                    branch_s, branch_s['pending']['revision'], oid,
                    event_intent=ei,
                    finish_gain=12 if is_immediate_finish else None,
                )
                rt.preflight_frames(self.codec, frames, 1)
                executed_branches.add(oid)

                npend = nxt.get('pending')
                if npend is None:
                    self.assertEqual(nxt['room_passed_count'], expected_root_step + 1)
                elif npend['kind'] == 'event':
                    _explore_event_tree(deepcopy(nxt), expected_root_step)
                    fin = _run_choice_option_to_idle(self.codec, branch_s, branch_s['pending']['revision'], oid)
                    self.assertIsNone(fin['pending'])
                    self.assertEqual(fin['room_passed_count'], expected_root_step + 1)
                elif npend['kind'] == 'battle':
                    win_s, notifs = _win_battle(nxt, nxt['node_id'], bid=9000 + oid)
                    rt.preflight_frames(self.codec, notifs, 1)
                    bp = npend['payload']
                    if bp['reward_mode'] == 'program':
                        choices = _unowned_treasures_by_tier(win_s, 1, max(1, win_s['attrs'].get(10, 3)))
                        res, _, bf = rt.resolve_event_battle(win_s, choices=choices, finish_gain=12)
                        rt.preflight_frames(self.codec, bf, 1)
                        res, _, cf = rt.claim_battle_treasure(res, res['pending']['revision'], choices[0], frozenset())
                        rt.preflight_frames(self.codec, cf, 1)
                    else:
                        need_room_fin = not (bp['resume_event_id'] > 0 or npend['queue'])
                        res, _, bf = rt.resolve_event_battle(win_s, finish_gain=12 if need_room_fin else None)
                        rt.preflight_frames(self.codec, bf, 1)
                        if res.get('pending') and res['pending']['kind'] == 'event':
                            _explore_event_tree(deepcopy(res), expected_root_step)
                            res = _run_choice_option_to_idle(self.codec, branch_s, branch_s['pending']['revision'], oid)
                    self.assertIsNone(res['pending'])
                    self.assertEqual(res['room_passed_count'], expected_root_step + 1)
                else:
                    raise AssertionError(f'unexpected pending: {npend}')

        for root_eid in ed.CHOICE_EVENT_POOL:
            s_root = deepcopy(s_col3)
            # Give clean test inventory so resource-gated / discard / upgrade branches are exercisable too
            n302 = next(n for n in s_root['nodes'] if n['node_id'] == 302)
            n302['node_type'] = 7
            n302['param'] = root_eid
            s_root['attrs'][6] = 500
            s_root['attrs'][7] = 5
            s_root['attrs'][4] = 1
            s_root['attrs'][5] = 5
            s_root['attrs'][20] = 300
            s_root['treasures'] = [
                {'id': tid, 'rare': 1} for tid in _unowned_treasures_by_tier(s_root, 1, 3)
            ]
            # Own one pool301 & one pool302 relic for cond 107 / action 8(-1) / action 10 branches
            if root_eid not in (10060, 10070):
                ev.apply_any_relic_acquisition(s_root, 1320002, frozenset(), source_type=2)
                p301.apply_relic_acquisition(s_root, 1310003, frozenset())

            opened, _, o_frames = rt.open_choice_event(s_root, 302)
            rt.preflight_frames(self.codec, o_frames, 1)
            traversed_roots.add(root_eid)
            _explore_event_tree(opened, s_root['room_passed_count'])

        self.assertEqual(traversed_roots, set(ed.CHOICE_EVENT_POOL))
        # All event rows unlocked by the 12 explicit local bindings are traversed; missing jump rows remain closed.
        self.assertEqual(len(visited_events), 124)
        self.assertGreaterEqual(len(executed_branches), 120)
        self.assertFalse(set(rules.OPTION_MISSING_EFFECT_RELIC_BINDINGS) & fail_closed_missing_eff)
        self.assertEqual(fail_closed_missing_eff, set())
        self.assertEqual(fail_closed_missing_jmp, set())

        # Surprise events 40010 (options 400101, 400102) and 40020 (option 400201)
        for sup_eid, opt_ids in ((40010, (400101, 400102)), (40020, (400201,))):
            for oid in opt_ids:
                s_sup = _start_run(_floor_choices(1, col3_node={'node_type': 9, 'param': sup_eid}))
                for nid, tier, bid in ((102, 1, 601), (201, 2, 602)):
                    wn, _ = _win_battle(s_sup, nid, bid=bid)
                    tn = _unowned_treasures_by_tier(wn, tier, 3)
                    rn = rt.prepare_battle_treasure_reward(wn, tn, 10, frozenset())
                    s_sup, _, _ = rt.claim_battle_treasure(rn, rn['pending']['revision'], tn[0], frozenset())
                o_sup, _, f1 = rt.open_surprise_event(s_sup, 302)
                rt.preflight_frames(self.codec, f1, 1)
                ei = ev.build_event_intent(o_sup, oid, rng=random.Random(99))
                c_sup, _, f2 = rt.choose_surprise_event(o_sup, o_sup['pending']['revision'], oid, event_intent=ei)
                rt.preflight_frames(self.codec, f2, 1)
                self.assertEqual(c_sup['pending']['payload']['options'], [])
                d_sup, _, f3 = rt.choose_surprise_event(c_sup, c_sup['pending']['revision'], 0, finish_gain=12)
                rt.preflight_frames(self.codec, f3, 1)
                self.assertEqual(d_sup['room_passed_count'], 3)

        # Rest events 50010 -> 500101 -> recruit_rest_heroes -> 50011 -> 500111/2/3 -> 50012 -> finish AND 500102 -> 50013
        s_rest = _start_run(_floor_choices(1, col3_node={'node_type': 6, 'param': 50010}))
        for nid, tier, bid in ((102, 1, 701), (201, 2, 702)):
            wn, _ = _win_battle(s_rest, nid, bid=bid)
            tn = _unowned_treasures_by_tier(wn, tier, 3)
            rn = rt.prepare_battle_treasure_reward(wn, tn, 10, frozenset())
            s_rest, _, _ = rt.claim_battle_treasure(rn, rn['pending']['revision'], tn[0], frozenset())
        s_rest['heroes'][0]['hp_ratio'] = 4000
        o_rest, _, f1 = rt.open_rest_event(s_rest, 302)
        rt.preflight_frames(self.codec, f1, 1)
        # Path A: 500101 -> recruit_rest_heroes -> 50011 -> 500112 (upgrade 1 rare1 treasure) -> 50012 -> opt 0
        c_rec, _, f2 = rt.choose_rest_event(
            o_rest, o_rest['pending']['revision'], 500101,
            recruit_candidates=[2001, 2002], recruit_step_gain=12,
        )
        rt.preflight_frames(self.codec, f2, 1)
        self.assertEqual(c_rec['heroes'][0]['hp_ratio'], 10000)
        self.assertEqual(c_rec['pending']['kind'], 'recruit')
        r_after, _, f3 = rt.recruit_rest_heroes(c_rec, c_rec['pending']['revision'], [2001])
        rt.preflight_frames(self.codec, f3, 1)
        self.assertEqual(r_after['pending']['kind'], 'event')
        self.assertEqual(r_after['pending']['payload']['event_id'], 50011)
        self.assertEqual(r_after['room_passed_count'], 2)  # not stepped yet!
        ei_up = ev.build_event_intent(r_after, 500112, rng=random.Random(11))
        u_after, _, f4 = rt.choose_rest_event(r_after, r_after['pending']['revision'], 500112, event_intent=ei_up)
        rt.preflight_frames(self.codec, f4, 1)
        self.assertEqual(u_after['pending']['payload'], {'event_id': 50012, 'options': []})
        done_rest, _, f5 = rt.choose_rest_event(u_after, u_after['pending']['revision'], 0, finish_gain=12)
        rt.preflight_frames(self.codec, f5, 1)
        self.assertIsNone(done_rest['pending'])
        self.assertEqual(done_rest['room_passed_count'], 3)

        # Path B: 500102 -> 50013 -> 500131 (+1 revive) / 500133 (+2 reset)
        o_rest2, _, _ = rt.open_rest_event(s_rest, 302)
        p_50013, _, f6 = rt.choose_rest_event(o_rest2, o_rest2['pending']['revision'], 500102, follow_event_id=50013)
        rt.preflight_frames(self.codec, f6, 1)
        self.assertEqual(p_50013['pending']['payload']['event_id'], 50013)
        r_500131, _, f7 = rt.choose_rest_event(p_50013, p_50013['pending']['revision'], 500131)
        rt.preflight_frames(self.codec, f7, 1)
        self.assertEqual(r_500131['attrs'][4], 1)

        # Ending 60010 on Floor 3 (600101 -> 60011 -> opt 0 -> boss 703 becomes 4103301 and ending_id=1)
        s_f3 = _floor3_ready_for_603(_start_run(_floor_choices(1)))
        o_end, _, f_e1 = rt.open_ending_event(s_f3, 603, cross_run_context=_zero_cross_run_context())
        rt.preflight_frames(self.codec, f_e1, 1)
        self.assertEqual(o_end['pending']['payload'], {'event_id': 60010, 'options': [600101]})
        c_end, _, f_e2 = rt.choose_ending_event(o_end, o_end['pending']['revision'], 600101)
        rt.preflight_frames(self.codec, f_e2, 1)
        self.assertEqual(c_end['ending_id'], 1)
        self.assertEqual(next(n for n in c_end['nodes'] if n['node_id'] == 703)['param'], 4103301)
        d_end, _, f_e3 = rt.choose_ending_event(c_end, c_end['pending']['revision'], 0, finish_gain=12)
        rt.preflight_frames(self.codec, f_e3, 1)
        self.assertEqual(next(n for n in d_end['nodes'] if n['node_id'] == 703)['state'], 0)

    def test_pool302_all_6_relics_signed_codec_reversal_and_unmasked_1052(self):
        """All 6 pool302 relics project cleanly, encode signed attrs to sc_88013, affect shop/heal/weights, and reverse cleanly."""
        s = _start_run(_floor_choices(1))
        s['attrs'][18] = 100  # e.g. from 1310011 (+10%) so -300/1000 rate (-30) is directly measurable!
        for rid in sorted(ed.POOL302_ID_SET):
            adds, _i, _o, _m = ev.apply_any_relic_acquisition(s, rid, frozenset(), source_type=2)
            self.assertEqual(adds, [rid])
        self.assertEqual(s['attrs'][2], -3)
        self.assertEqual(s['attrs'][11], 1200)
        self.assertEqual(s['attrs'][18], 70)
        self.assertEqual(s['attrs'][14], 760)
        eff_ids = {e['effect_id'] for e in s['effects']}
        self.assertTrue({13200021, 13200061, 13200062} <= eff_ids)

        # Signed attrs[2] == -3 encodes to uint32 on sc_88013 via preflight_frames without CodecError
        init_frames = rt.initialization_notifications({'active': s})
        rt.preflight_frames(self.codec, init_frames, 1)
        sc88013_body = dict(init_frames)[88013]['attr_list']
        self.assertEqual(next(x['value'] for x in sc88013_body if x['attr_id'] == 2), (-3) & 0xFFFFFFFF)

        # Shop price reflects 1320003 (+20% via attr 11 = 1200) and keeps non-pool301 effect 13200062 intact
        self.assertEqual(p301.compute_shop_price(1410101, 1, s['attrs'], 100, has_discount_mechanism=False), 120)

        # Removing 1320001, 1320003, 1320004, 1320006 reverses exact deltas and clears 13200062
        for rid in sorted(ed.POOL302_ID_SET):
            ev.remove_owned_relic(s, rid)
        self.assertEqual(s['attrs'][2], 0)
        self.assertEqual(s['attrs'][11], 1000)
        self.assertEqual(s['attrs'][18], 100)
        self.assertEqual(s['attrs'][14], 750)
        self.assertEqual(s['effects'], [])

    def test_cross_run_conditions_unknown_zero_and_satisfied_zero_mutation(self):
        """Cross-run conditions 201/202/203/204 fail closed with zero mutation on unknown context, return False on explicit zero context, and unlock when satisfied."""
        s = _start_run(_floor_choices(1))
        for cid in (8011, 8511, 8551, 9001):
            snap = deepcopy(s)
            self.assertEqual(ev.evaluate_condition(s, cid, cross_run_context=None), 'unknown')
            self.assertEqual(ev.evaluate_condition(s, cid, cross_run_context={'save_id': '22222222-2222-4222-8222-222222222222'}), 'unknown')
            self.assertIs(ev.evaluate_condition(s, cid, cross_run_context=_zero_cross_run_context()), False)
            self.assertEqual(s, snap)

        satisfied = {
            'save_id': _SAVE_ID,
            'difficulty_clears': {1: 1},
            'ending_clears': {1: 1, 2: 1, 3: 1},
            'unlocked_tech': [10999],
            'tutorial_completed': True,
        }
        for cid in (8011, 8511, 8551, 9001):
            self.assertIs(ev.evaluate_condition(s, cid, cross_run_context=satisfied), True)

        # Option 600203 has hide_flag=1 and conditions 6002031 (202 [2,1]) & 6002032 (202 [3,1])
        before_s = deepcopy(s)
        with self.assertRaisesRegex(ValueError, 'rogue-cross-run-context-unknown'):
            ev.resolve_event_options(s, 60020, cross_run_context=None)
        self.assertEqual(s, before_s)
        self.assertEqual(ev.resolve_event_options(s, 60020, cross_run_context=_zero_cross_run_context()), [600201, 600202])
        self.assertEqual(ev.resolve_event_options(s, 60020, cross_run_context=satisfied), [600201, 600202, 600203])

        # Condition 205 reads max(mech_total, attr1) so ending 600104 unlocks at mech_total >= 300 even when attr1 wrapped, while ending 6 fails closed!
        s_f3 = _floor3_ready_for_603(s)
        s_f3['attrs'][1] = 20
        s_f3['mech_total'] = 310
        o_f3, _, f_end = rt.open_ending_event(s_f3, 603, cross_run_context=_zero_cross_run_context())
        rt.preflight_frames(self.codec, f_end, 1)
        self.assertEqual(o_f3['pending']['payload']['options'], [600101, 600104])
        snap_f3 = deepcopy(o_f3)
        with self.assertRaisesRegex(ValueError, 'rogue-ending-room-unsupported:4004'):
            rt.choose_ending_event(o_f3, o_f3['pending']['revision'], 600104)
        self.assertEqual(o_f3, snap_f3)

    def test_pending_head_guards_opt0_rejection_and_zero_rng_cold_replay(self):
        """Reject opt_id=0 on non-event heads and wrong heads with zero mutation; cold JSON replay + render invoke zero RNG."""
        s = _start_run(_floor_choices(1, col3_node={'node_type': 7, 'param': 30070}))
        # Build battle victory / reward / event-battle / mechanism heads cleanly and test opt_id=0 rejection
        w1, _ = _win_battle(s, 102, bid=801)
        t1 = _unowned_treasures_by_tier(w1, 1, 3)
        r_head = rt.prepare_battle_treasure_reward(w1, t1, 15, frozenset())
        snap_r = deepcopy(r_head)
        with self.assertRaises(ValueError):
            rt.authorize_pending_action(r_head, 'event_option', r_head['pending']['revision'], 0)
        self.assertEqual(r_head, snap_r)

        s2, _, _ = rt.claim_battle_treasure(r_head, r_head['pending']['revision'], t1[0], frozenset())
        w2, _ = _win_battle(s2, 201, bid=802)
        t2 = _unowned_treasures_by_tier(w2, 2, 3)
        r2 = rt.prepare_battle_treasure_reward(w2, t2, 15, frozenset())
        s3, _, _ = rt.claim_battle_treasure(r2, r2['pending']['revision'], t2[0], frozenset())

        opened, _, _ = rt.open_choice_event(s3, 302)
        # opt_id=0 rejected on non-empty options with zero mutation
        snap_o = deepcopy(opened)
        with self.assertRaises(ValueError):
            rt.choose_choice_event(opened, opened['pending']['revision'], 0)
        self.assertEqual(opened, snap_o)

        # Convert to event battle (300701) -> kind='battle' -> opt_id=0 and wrong action rejected with zero mutation
        bat_head, _, _ = rt.choose_choice_event(opened, opened['pending']['revision'], 300701)
        snap_b = deepcopy(bat_head)
        with self.assertRaises(ValueError):
            rt.authorize_pending_action(bat_head, 'event_option', bat_head['pending']['revision'], 0)
        with self.assertRaises(ValueError):
            rt.choose_choice_event(bat_head, bat_head['pending']['revision'], 300701)
        self.assertEqual(bat_head, snap_b)

        # Cold JSON roundtrip + fixed intent replay + initialization_notifications render use ZERO RNG
        cold_state = _json_cold_roundtrip(s3)
        fixed_intent = ev.build_event_intent(s3, 300701, rng=random.Random(1))

        def _forbid_rng(*_a, **_kw):
            raise AssertionError('RNG called during replay/cold-render!')

        with patch('random.Random.randint', _forbid_rng), \
             patch('random.Random.choice', _forbid_rng), \
             patch('random.Random.sample', _forbid_rng), \
             patch('random.Random.random', _forbid_rng):
            cold_open, _, cf1 = rt.open_choice_event(cold_state, 302)
            live_open, _, lf1 = rt.open_choice_event(deepcopy(s3), 302)
            self.assertEqual(cold_open, live_open)
            self.assertEqual(cf1, lf1)
            cold_bat, _, cf2 = rt.choose_choice_event(cold_open, cold_open['pending']['revision'], 300701, event_intent=fixed_intent)
            live_bat, _, lf2 = rt.choose_choice_event(live_open, live_open['pending']['revision'], 300701, event_intent=fixed_intent)
            self.assertEqual(cold_bat, live_bat)
            self.assertEqual(cf2, lf2)
            render_frames = rt.initialization_notifications({'active': cold_bat})
            rt.preflight_frames(self.codec, render_frames, 1)


if __name__ == '__main__':
    unittest.main()
