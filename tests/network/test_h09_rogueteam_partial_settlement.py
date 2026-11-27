from copy import deepcopy
import hashlib
import json
import unittest

from unittest.mock import patch

from v5_server.business import h09_rogueteam as rt
from v5_server.business import h09_rogueteam_progression as progression
from v5_server.network.codec import Codec

from tests.network import (
    test_h09_rogueteam_configured_run as cfg_run,
    test_h09_rogueteam_natural_run as natural,
    test_h09_rogueteam_story_routes as story_routes,
)


def _end_kv(report):
    return {row['key']: row['value'] for row in report['end_info_list']}


def _collection_map(driver):
    return story_routes.RogueStoryRoutesTests._illustrated_collection(driver)


class _ConfiguredRunDriver(cfg_run._ConfiguredStoryDriver):
    configured_difficulty = 3
    configured_maximum = 3
    configured_tech = ()

    def enter_and_win_configured_battle(self, target, *, drop_intent=None, choices=None,
                                        step_gain=15, record_pairs=None, team=None):
        selected_state = rt.select_battle_node(self.state, target)
        sel_node = next(n for n in selected_state['nodes'] if n['node_id'] == target)
        attempt = selected_state['next_attempt']
        bid = 2**40 + attempt
        prepared, identity = rt.prepare_battle(
            selected_state, battle_type=78, destination=target,
            battle_times=1, bid=bid, attempt=attempt, team=team)
        report = {
            'battle_type': 78,
            'battle_times': 1,
            'battle_id': bid,
            'characters': [{'hero_id': h['hero_id'], 'hp': h['hp_ratio'], 'max_hp': 10000}
                           for h in prepared['heroes']],
            'record_data_ids': [k for k, _ in (record_pairs or ())],
            'record_data_numbers': [v for _, v in (record_pairs or ())],
        }
        won, _, notifications = rt.apply_battle_result(prepared, identity, 1, report)
        self.preflight(notifications)

        if drop_intent is None:
            quality = 3 if sel_node['node_type'] == 3 else (2 if sel_node['node_type'] == 2 else 1)
            drop_intent = {'branch': 'program', 'quality': quality}
        domain = rt.configured_primary_drop_domain(won, **drop_intent)
        choices = domain['candidates'][:domain['count']] if choices is None else choices

        pending_state = rt.prepare_configured_battle_reward(
            won, drop_intent, choices, step_gain, self.collection_set)
        self.preflight(rt.configured_battle_reward_notifications(won, pending_state))
        head = pending_state['pending']['payload']
        chosen = head['candidates'][0]
        followup = None
        m_choices = None
        if pending_state['pending']['queue']:
            nxt = rt.configured_followup_reward_domain(
                pending_state, pending_state['pending']['revision'], chosen, self.collection_set)
            followup = nxt['candidates'][:nxt['count']] if nxt['required'] else None
        if followup is None:
            gain = pending_state['pending']['payload']['step_gain']
            if pending_state['attrs'][1] + rt._effective_step_gain(pending_state, gain) >= pending_state['attrs'][20]:
                m_choices = self.available_mechanism_choices()
        claimed, effect, frames = rt.claim_configured_reward(
            pending_state, pending_state['pending']['revision'], chosen,
            self.collection_set, followup_choices=followup, mechanism_choices=m_choices)
        self.preflight(frames)
        self._record_external_effect('configured_reward', effect)

        while claimed.get('pending') is not None:
            pend = claimed['pending']
            if pend['kind'] == 'reward':
                cand = pend['payload']['candidates'][0]
                nxt = rt.configured_followup_reward_domain(
                    claimed, pend['revision'], cand, self.collection_set)
                nxt_choices = nxt['candidates'][:nxt['count']] if nxt['required'] else None
                m2 = None
                if nxt_choices is None:
                    gain2 = pend['payload']['step_gain']
                    if claimed['attrs'][1] + rt._effective_step_gain(claimed, gain2) >= claimed['attrs'][20]:
                        m2 = self.available_mechanism_choices()
                claimed, eff, f2 = rt.claim_configured_reward(
                    claimed, pend['revision'], cand, self.collection_set,
                    followup_choices=nxt_choices, mechanism_choices=m2)
                self.preflight(f2)
                self._record_external_effect('configured_followup', eff)
            elif pend['kind'] == 'mechanism':
                m_item = pend['payload']['candidates'][0]
                claimed, eff, f2 = rt.claim_threshold_mechanism(
                    claimed, pend['revision'], m_item, self.collection_set)
                self.preflight(f2)
                self._record_external_effect('configured_mechanism', eff)
            else:
                raise AssertionError(f'unexpected pending kind: {pend["kind"]}')

        self.metadata['active'] = claimed
        return self.state


class PartialSettlementAndStartIsolationTests(unittest.TestCase):
    def test_partial_settlement_rejects_cross_context_or_malformed_battle_identity(self):
        _old, started = cfg_run._start_configured(difficulty=2, maximum=2)
        selected = rt.select_battle_node(started['active'], 102)
        fighting, identity = rt.prepare_battle(selected, battle_type=78,
            destination=102, battle_times=1, bid=10001, attempt=1,
            team=[{'hero_id': 1001, 'temp_id': 0}])
        active = deepcopy(started)
        active['active'] = fighting
        won, _evidence, _notes = rt.apply_battle_result(fighting, identity, 1, None)
        won_meta = deepcopy(started)
        won_meta['active'] = won
        dead_won, _fact, _updates = rt.apply_battle_result(fighting, identity, 1, {
            'characters': [{'hero_id': 1001, 'hp': 0, 'max_hp': 10000}],
        })
        dead_meta = deepcopy(started)
        dead_meta['active'] = dead_won
        rt.prepare_partial_settlement(dead_meta, 1700001001, {}, [], 2)
        self.assertEqual(dead_meta['active']['heroes'][0]['hp_ratio'], 0)
        mutations = {
            'floor': 3, 'hidden': True, 'map_id': 2, 'node_id': 203,
            'stage': 4101201, 'tactic_camp': 1, 'attempt': 2, 'bid': True,
            'pending_revision': 1, 'run_id': True, 'policy': [],
            'team': [{'hero_id': 1002, 'temp_id': 0}],
        }
        for original, key in ((active, 'battle_attempt'), (won_meta, 'battle_victory')):
            # Correct current identities, including a real non-final win, remain
            # valid abandonment inputs; this helper never grants pending drops.
            rt.prepare_partial_settlement(original, 1700001001, {}, [], 2)
            for field, value in mutations.items():
                with self.subTest(key=key, field=field):
                    bad = deepcopy(original)
                    target = bad['active'][key]
                    target = target['identity'] if key == 'battle_victory' else target
                    target[field] = value
                    before = deepcopy(bad)
                    with self.assertRaises(ValueError):
                        rt.prepare_partial_settlement(bad, 1700001001, {}, [], 2)
                    self.assertEqual(bad, before)
            for field in ('floor', 'stage', 'pending_revision'):
                bad = deepcopy(original)
                target = bad['active'][key]
                target = target['identity'] if key == 'battle_victory' else target
                target.pop(field)
                with self.assertRaises(ValueError):
                    rt.prepare_partial_settlement(bad, 1700001001, {}, [], 2)

    @classmethod
    def setUpClass(cls):
        with open(natural._SCHEMA_PATH, 'rb') as stream:
            payload = stream.read()
        cls.codec = Codec(payload, hashlib.sha256(payload).hexdigest())

    def _preflight(self, frames):
        checked = rt.preflight_frames(self.codec, frames, 1)
        self.assertEqual(len(checked), len(frames))
        return checked

    def test_c1_force_configured_bool_contract_and_single_cast_max_isolation(self):
        floor = cfg_run._default_floor()
        meta = {'_next_run': 21, 'active': None, 'unlocked_tech': [], 'single_cast_max': 777}
        before = deepcopy(meta)
        heroes = [{'hero_id': 1001, 'temp_id': 0, 'hp_ratio': 10000}]
        owned = set(natural._OWNED_HEROES)

        for bad_force in (0, 1, None, 'true', [], {}):
            with self.assertRaisesRegex(ValueError, 'rogue-start-config-invalid'):
                rt.start_configured_run(
                    meta, natural._SAVE_ID, heroes, owned, floor, started_at=1700001000,
                    difficulty=1, maximum_difficulty=1, force_configured=bad_force)
            self.assertEqual(meta, before)

        default = rt.start_default_run(
            meta, natural._SAVE_ID, [{'hero_id': 1001, 'temp_id': 0}], owned, floor, started_at=1700001000)
        unforced = rt.start_configured_run(
            meta, natural._SAVE_ID, heroes, owned, floor, started_at=1700001000,
            difficulty=1, maximum_difficulty=1, force_configured=False)
        self.assertEqual(unforced, default)
        self.assertNotIn('run_config', unforced['active'])
        self.assertEqual(unforced['single_cast_max'], 777)
        self.assertEqual(unforced['active']['single_cast_max'], 777)

        forced = rt.start_configured_run(
            meta, natural._SAVE_ID, heroes, owned, floor, started_at=1700001000,
            difficulty=1, maximum_difficulty=1, force_configured=True)
        self.assertEqual(meta, before)
        self.assertIn('run_config', forced['active'])
        self.assertEqual(forced['active']['run_config']['score_rate'], 100)
        self.assertEqual(forced['active']['run_config']['unlocked_tech'], [])
        self.assertEqual(forced['single_cast_max'], 777)
        self.assertEqual(forced['active']['single_cast_max'], 0)

        diff2 = rt.start_configured_run(
            meta, natural._SAVE_ID, heroes, owned, floor, started_at=1700001000,
            difficulty=2, maximum_difficulty=3, force_configured=False)
        self.assertIn('run_config', diff2['active'])
        self.assertEqual(diff2['single_cast_max'], 777)
        self.assertEqual(diff2['active']['single_cast_max'], 0)

    def test_c3_zero_room_abandon_returns_zero_points_and_keeps_committed_collection(self):
        floor = cfg_run._default_floor()
        meta = {'_next_run': 21, 'active': None, 'unlocked_tech': [], 'single_cast_max': 250}
        started = rt.start_configured_run(
            meta, natural._SAVE_ID, [{'hero_id': 1001, 'temp_id': 0, 'hp_ratio': 10000}],
            set(natural._OWNED_HEROES), floor, started_at=1700001000,
            difficulty=1, maximum_difficulty=3, force_configured=True)
        cold = json.loads(json.dumps(started))
        # JSON cold load converts integer attrs keys back to str unless restored by loader.
        cold['active']['attrs'] = {int(k): v for k, v in cold['active']['attrs'].items()}
        cold['active']['single_cast_max'] = 410
        before = deepcopy(cold)

        committed_collection = {1: [1410101], 5: [1]}
        committed_new = [1410101]
        settled, report, effect = rt.prepare_partial_settlement(
            cold, 1700001000, committed_collection, committed_new, 3)
        self.assertEqual(cold, before)
        self.assertIsNone(settled['active'])
        self.assertEqual(settled['single_cast_max'], 410)

        kv = _end_kv(report)
        self.assertEqual(kv[1], 0)
        self.assertEqual(kv[2], 0)
        self.assertEqual(kv[6], 0)
        self.assertEqual(kv[7], 0)
        self.assertEqual(kv[8], 0)
        self.assertEqual(kv[100], 0)
        self.assertEqual(kv[101], 0)
        self.assertEqual(report['total_time'], 1)
        self.assertEqual(report['collection_list'], [{'type': 1, 'item_list': [1410101]}, {'type': 5, 'item_list': [1]}])
        self.assertEqual(report['unlock_collection'], [1410101])
        self.assertEqual(effect['ending_id'], 4)
        self.assertEqual(effect['max_difficulty'], 3)
        self.assertEqual(effect['point_delta'], 0)
        self.assertEqual(effect['wallet_rewards'], [{'id': 70, 'num': 0}, {'id': 71, 'num': 0}])
        self.assertTrue(effect['requires_permanent_report_index'])
        self._preflight([(88307, report)])

        # Also rejected on settled metadata (no active run) and zero mutation.
        with self.assertRaisesRegex(ValueError, 'rogue-settlement-invalid'):
            rt.prepare_partial_settlement(settled, 1700001050, committed_collection, committed_new, 3)

    def test_c3_floor1_room_cross_floor_and_open_pending_or_lease_abandonment(self):
        driver = _ConfiguredRunDriver(self.codec)
        driver.metadata['single_cast_max'] = 500
        driver.start({})
        self.assertEqual(driver.state['single_cast_max'], 0)
        self.assertEqual(driver.metadata['single_cast_max'], 500)

        # Complete first room (normal battle on 102) cleanly and verify global max preserved when run max < 500,
        # and upgraded when run max = 900 > 500.
        s1 = driver.enter_and_win_configured_battle(102)
        self.assertEqual(s1['room_passed_count'], 1)
        self.assertEqual(s1['single_cast_max'], 0)
        meta_low = deepcopy(driver.metadata)
        settled_low, _, _ = rt.prepare_partial_settlement(
            meta_low, 1700002000, _collection_map(driver), sorted(driver.new_collection), 3)
        self.assertEqual(settled_low['single_cast_max'], 500)

        meta1 = deepcopy(driver.metadata)
        meta1['active']['single_cast_max'] = 900
        rate = s1['run_config']['score_rate']
        expected_base_1 = (1 * 1000 + 100 * 1 + 100 * len(s1['treasures']) +
                           200 * sum(str(i).startswith('13') for i in s1['other_items']) +
                           100 * sum(str(i).startswith('12') for i in s1['other_items']) +
                           100 * 1)
        expected_final_1 = expected_base_1 * rate // 100
        settled1, rep1, eff1 = rt.prepare_partial_settlement(
            meta1, 1700002000, _collection_map(driver), sorted(driver.new_collection), 3)
        # Idempotent helper call does not mutate meta1 or clear its active state until outer commits settled1.
        settled1_b, rep1_b, eff1_b = rt.prepare_partial_settlement(
            meta1, 1700002000, _collection_map(driver), sorted(driver.new_collection), 3)
        self.assertEqual((settled1, rep1, eff1), (settled1_b, rep1_b, eff1_b))
        self.assertEqual(settled1['single_cast_max'], 900)
        kv1 = _end_kv(rep1)
        self.assertEqual(kv1[1], 0)
        self.assertEqual(kv1[2], 1)
        self.assertEqual(kv1[6], 1)
        self.assertEqual(kv1[100], expected_base_1)
        self.assertEqual(kv1[101], expected_final_1)
        self.assertEqual(eff1['ending_id'], 4)
        self.assertEqual(eff1['max_difficulty'], 3)
        self.assertEqual(eff1['wallet_rewards'], [{'id': 70, 'num': expected_final_1 * 6 // 1000},
                                                   {'id': 71, 'num': expected_final_1 // 1000}])
        self.assertEqual(rep1['total_time'], 1000)
        self._preflight([(88307, rep1)])

        # Open a shop room on 203 -> pending shop is discarded on partial settlement (unbought shop does not score).
        shop_progs = [i for i in rt.SHOP['treasures'] if i not in {t['id'] for t in driver.state['treasures']}][:2]
        shop_rels = [i for i in rt.SHOP['relics'] if i not in driver.state['other_items']][:2]
        shop_state = deepcopy(driver.state)
        next(n for n in shop_state['nodes'] if n['node_id'] == 203).update({'node_type': 5, 'param': 0})
        shop_open_cand = rt.open_basic_shop(
            shop_state, 203, shop_progs + shop_rels, 15, driver.collection_set)
        shop_frames = rt.shop_open_notifications(shop_open_cand, before=shop_state)
        self._preflight(shop_frames)
        shop_meta = deepcopy(driver.metadata)
        shop_meta['active'] = shop_open_cand
        shop_before = deepcopy(shop_meta)
        settled_shop, rep_shop, eff_shop = rt.prepare_partial_settlement(
            shop_meta, 1700002100, _collection_map(driver), sorted(driver.new_collection), 3)
        self.assertEqual(shop_meta, shop_before)
        self.assertIsNone(settled_shop['active'])
        self.assertEqual(_end_kv(rep_shop)[2], 1)
        self.assertEqual(_end_kv(rep_shop)[3], len(s1['treasures']))
        self.assertEqual(_end_kv(rep_shop)[100], expected_base_1)
        self._preflight([(88307, rep_shop)])

        # Open a real battle_attempt lease on 203 -> abandonment drops lease without fabricating victory.
        sel_203 = rt.select_battle_node(driver.state, 203)
        att = sel_203['next_attempt']
        prep_203, ident_203 = rt.prepare_battle(
            sel_203, battle_type=78, destination=203, battle_times=1, bid=2**40 + 99, attempt=att)
        lease_meta = deepcopy(driver.metadata)
        lease_meta['active'] = prep_203
        lease_settled, lease_rep, lease_eff = rt.prepare_partial_settlement(
            lease_meta, 1700002200, _collection_map(driver), sorted(driver.new_collection), 3)
        self.assertIsNone(lease_settled['active'])
        self.assertEqual(_end_kv(lease_rep)[2], 1)
        self.assertEqual(_end_kv(lease_rep)[100], expected_base_1)
        self._preflight([(88307, lease_rep)])

        # Non-final victory (battle_victory held before reward claim) ALSO settles safely without claiming drops!
        won_203, _, wf_203 = rt.apply_battle_result(prep_203, ident_203, 1, None)
        self._preflight(wf_203)
        nonfinal_meta = deepcopy(driver.metadata)
        nonfinal_meta['active'] = won_203
        _, nonfinal_rep, _ = rt.prepare_partial_settlement(
            nonfinal_meta, 1700002250, _collection_map(driver), sorted(driver.new_collection), 3)
        self.assertEqual(_end_kv(nonfinal_rep)[2], 1)
        self.assertEqual(_end_kv(nonfinal_rep)[100], expected_base_1)

        # Now actually advance through floor 1 -> floor 2 -> check floor 2 clean=0 uses floor*1000 only (not cross-floor clean).
        driver.enter_and_win_configured_battle(203)
        driver.resolve_choice_room(302, 100401, finish_gain=15)
        driver.resolve_choice_room(401, 100401, finish_gain=15)
        driver.resolve_choice_room(502, 100401, finish_gain=15)
        driver.visit_shop(603, step_gain=15, buy_indices=(), mechanism_choices=driver.available_mechanism_choices())
        driver.enter_and_win_configured_battle(703)
        self.assertEqual(driver.state['floor_state'], 1)

        driver.advance_to_next_floor(2, {})
        self.assertEqual(driver.state['floor'], 2)
        self.assertGreaterEqual(driver.state['room_passed_count'], 7)
        s_f2 = driver.state
        f2_settled, f2_rep, f2_eff = rt.prepare_partial_settlement(
            deepcopy(driver.metadata), 1700002500, _collection_map(driver), sorted(driver.new_collection), 3)
        kv2 = _end_kv(f2_rep)
        expected_base_2 = (2 * 1000 + 100 * len(s_f2['treasures']) +
                           200 * sum(str(i).startswith('13') for i in s_f2['other_items']) +
                           100 * sum(str(i).startswith('12') for i in s_f2['other_items']))
        expected_final_2 = expected_base_2 * rate // 100
        self.assertEqual(kv2[1], 1)  # max(0, 2 - 1)
        self.assertEqual(kv2[2], 0)  # current floor 2 clean only, never substituted by room_passed_count
        self.assertEqual(kv2[100], expected_base_2)
        self.assertEqual(kv2[101], expected_final_2)
        self.assertEqual(f2_eff['ending_id'], 4)
        self.assertEqual(f2_eff['max_difficulty'], 3)
        self._preflight([(88307, f2_rep)])

    def test_c3_final_boss_victory_and_plot_cannot_be_bypassed_and_diff_victories_fix_key100(self):
        class _Diff3Ending2Driver(cfg_run._ConfiguredStoryDriver):
            configured_difficulty = 3
            configured_maximum = 3

        route = story_routes.RogueStoryRoutesTests()
        route.codec = self.codec
        with patch.object(story_routes, 'StoryRunDriver', _Diff3Ending2Driver):
            driver = route._driver_at_floor2_story()
            driver.resolve_story_event(403, [600201, 600211])
            route._finish_floor2(driver)
            route._advance_and_finish_floor3_before_ending(driver)
        ended = driver.resolve_story_event(603, [600102])
        self.assertEqual(ended['ending_id'], 2)

        # Active before winning 703 CAN still abandon (key 1 = max(0, 3-1) = 2), while NOT unlocking diff 4!
        pre_boss_meta = deepcopy(driver.metadata)
        pre_settled, pre_rep, pre_eff = rt.prepare_partial_settlement(
            pre_boss_meta, 1700002800, story_routes.RogueStoryRoutesTests._illustrated_collection(driver),
            driver.new_collection, 3)
        self.assertEqual(_end_kv(pre_rep)[1], 2)
        self.assertEqual(pre_eff['max_difficulty'], 3)
        self.assertEqual(pre_eff['ending_id'], 4)
        self.assertNotIn(4, {r['type']: r['item_list'] for r in pre_rep['collection_list']}.get(5, []))

        # Once 703 final boss is won (battle_victory on node_type=4), partial settlement MUST reject!
        won_703, _ = driver.enter_and_win_battle(703, step_gain=15)
        won_meta = deepcopy(driver.metadata)
        won_meta['active'] = won_703
        with self.assertRaisesRegex(ValueError, 'rogue-settlement-invalid'):
            rt.prepare_partial_settlement(
                won_meta, 1700002900, story_routes.RogueStoryRoutesTests._illustrated_collection(driver),
                driver.new_collection, 3)

        # ending_plot and ready_settle MUST also reject partial settlement and require plot+victory helper!
        finished = rt.finish_configured_final_boss(won_703, 15, collection=driver.collection_set)
        plot_meta = deepcopy(driver.metadata)
        plot_meta['active'] = finished
        with self.assertRaisesRegex(ValueError, 'rogue-settlement-invalid'):
            rt.prepare_partial_settlement(
                plot_meta, 1700002950, story_routes.RogueStoryRoutesTests._illustrated_collection(driver),
                driver.new_collection, 3)

        ready = rt.confirm_configured_ending_plot(finished)
        ready_meta = deepcopy(driver.metadata)
        ready_meta['active'] = ready
        with self.assertRaisesRegex(ValueError, 'rogue-settlement-invalid'):
            rt.prepare_partial_settlement(
                ready_meta, 1700003000, story_routes.RogueStoryRoutesTests._illustrated_collection(driver),
                driver.new_collection, 3)

        # Victory settlement fixes key 100 = base_score, key 101 = final_score (scaled at diff 3!).
        settled_win, win_rep, win_eff = rt.prepare_configured_story_settlement(
            ready_meta, 1700003000, story_routes.RogueStoryRoutesTests._illustrated_collection(driver),
            driver.new_collection, 3)
        win_kv = _end_kv(win_rep)
        self.assertGreater(ready['run_config']['score_rate'], 100)
        self.assertEqual(win_kv[1], 3)
        self.assertLess(win_kv[100], win_kv[101])
        expected_final = win_kv[100] * ready['run_config']['score_rate'] // 100
        self.assertEqual(win_kv[101], expected_final)
        self.assertEqual(win_eff['point_delta'], expected_final)
        self.assertEqual(win_eff['max_difficulty'], 4)
        self._preflight([(88307, win_rep)])

    def test_c3_strict_malformed_bool_and_overflow_guards_zero_mutation(self):
        floor = cfg_run._default_floor()
        meta = {'_next_run': 21, 'active': None, 'unlocked_tech': [], 'single_cast_max': 10}
        started = rt.start_configured_run(
            meta, natural._SAVE_ID, [{'hero_id': 1001, 'temp_id': 0, 'hp_ratio': 10000}],
            set(natural._OWNED_HEROES), floor, started_at=1700001000,
            difficulty=1, maximum_difficulty=2, force_configured=True)

        # Non-configured default run must be rejected by prepare_partial_settlement.
        default_run = rt.start_default_run(
            meta, natural._SAVE_ID, [{'hero_id': 1001, 'temp_id': 0}],
            set(natural._OWNED_HEROES), floor, started_at=1700001000)
        before_def = deepcopy(default_run)
        with self.assertRaisesRegex(ValueError, 'rogue-settlement-invalid'):
            rt.prepare_partial_settlement(default_run, 1700001050, {}, [], 1)
        self.assertEqual(default_run, before_def)

        def assert_rejected(mut_meta, now_val=1700001050, coll=None, new_coll=None, max_d=2):
            snap = deepcopy(mut_meta)
            c_arg = {} if coll is None else coll
            n_arg = [] if new_coll is None else new_coll
            with self.assertRaises(ValueError):
                rt.prepare_partial_settlement(mut_meta, now_val, c_arg, n_arg, max_d)
            self.assertEqual(mut_meta, snap)

        # Malformed now / time ordering / bool / uint bounds.
        assert_rejected(deepcopy(started), now_val=1700000999)
        assert_rejected(deepcopy(started), now_val=True)
        assert_rejected(deepcopy(started), now_val=2**32)
        assert_rejected(deepcopy(started), max_d=True)
        assert_rejected(deepcopy(started), max_d=1)  # mismatches maximum_difficulty=2

        bad_next = deepcopy(started)
        bad_next['_next_run'] = bad_next['active']['run_id']
        assert_rejected(bad_next)

        bad_scm = deepcopy(started)
        bad_scm['active']['single_cast_max'] = rt.MAX_VALUE + 1
        assert_rejected(bad_scm)

        bad_bool = deepcopy(started)
        bad_bool['active']['room_passed_count'] = True
        assert_rejected(bad_bool)

        bad_pending = deepcopy(started)
        bad_pending['active']['pending'] = {'bad': 1}
        assert_rejected(bad_pending)

        bad_final_node = deepcopy(started)
        bad_final_node['active']['nodes'][0]['node_type'] = 4
        bad_final_node['active']['nodes'][0]['state'] = 3
        assert_rejected(bad_final_node)

        # Unhashable/bool/tactic IDs rejected cleanly in collection/new_collection without TypeError.
        assert_rejected(deepcopy(started), coll={1: [{'x': 1}]})
        assert_rejected(deepcopy(started), coll={True: [1410101]})
        assert_rejected(deepcopy(started), coll={1: [True]})
        assert_rejected(deepcopy(started), coll={3: [1500101]}, new_coll=[1500101])
        assert_rejected(deepcopy(started), coll={1: [1410101]}, new_coll=[{'bad': 1}])
        assert_rejected(deepcopy(started), coll={1: [1410101]}, new_coll=[True])
        assert_rejected(deepcopy(started), coll={}, new_coll=[1410101])

        # Explicit overflow guard on > uint32 score.
        overflow_state = deepcopy(started['active'])
        overflow_state['room_passed_count'] = 1
        overflow_state['treasures'] = [{'id': 1410101, 'rare': 1}] * ((2**32) // 100 + 10)
        with self.assertRaisesRegex(ValueError, 'rogue-settlement-invalid'):
            rt._compute_settlement_scores(overflow_state, partial=True)


if __name__ == '__main__':
    unittest.main()
