"""Narrow tests for pinned hall capacity, dorm occupancy, and settled human claim observation."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from v5_server.business import (
    h07_role_transactions as role_tx,
    h08_backhome_details as backhome_details,
    h08_canteen_business as canteen_business,
    h08_canteen_business_rules as v1_rules,
    h08_canteen_claim as canteen_claim,
    h08_dorm_preferences as dorm,
    h08_idol_pve as idol_pve,
    h09_backhome_skill_rules as skill_rules,
    h09_canteen_staff as canteen_staff,
)
from v5_server.business.h09_history import HistoryView
from v5_server.network.framing import ClientFrame


BASE_TS = int(datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc).timestamp())
GAMESETTING_SHA256 = '42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81'
BACKHOMECFG_SHA256 = '3bbf853bc475c4d40b4a29d0d697b712ccd1f7cca4ea24bd3fd90b1f4d27c938'


def _dorm_fixture(hall_occupants=(1039, 1049, 1095, 1053), private_rooms=None, open_hall=True):
    forms = (1084, 1284, 1039, 1049, 1095, 1053, 1011, 1020)
    archives = sorted({canteen_staff._FORM_ARCHIVE.get(hero_id, hero_id) for hero_id in (*forms, *hall_occupants)})
    own = {
        'hero_info_list': [{'hero_base_info': {'id': hero_id, 'level': 70}, 'unlock': 1} for hero_id in forms],
        'archives': [{'archive_id': arch_id} for arch_id in archives],
    }
    home, rich = backhome_details.fresh_backhome(own, BASE_TS)
    idol_overview, _ = idol_pve.fresh_idol_providers(own, BASE_TS)
    existing_ids = {row['archives_id'] for row in home['backhome_hero']}
    for arch_id in archives:
        if arch_id not in existing_ids:
            home['backhome_hero'].append({
                'archives_id': arch_id, 'hero_id': arch_id, 'fatigue': 120,
                'feed_times': 0, 'total_feed_times': 0, 'is_lock': 0,
            })
    home_rooms = []
    rich_dorms = []
    if open_hall:
        home_rooms.append({'id': 5, 'pos_id': 0, 'archives_id': list(hall_occupants),
                           'exp': 0, 'liked_num': 0, 'give_furnitures': []})
        rich_dorms.append({'id': 5, 'pos_id': 0, 'archives_id': list(hall_occupants),
                           'exp': 0, 'liked_num': 0, 'give_furnitures': [],
                           'layout': {'temp_id': 0, 'furniture_pos_list': []}})
    for room_id, occupants in (private_rooms or {}).items():
        home_rooms.append({'id': room_id, 'pos_id': 1, 'archives_id': list(occupants),
                           'exp': 400, 'liked_num': 0, 'give_furnitures': []})
        rich_dorms.append({'id': room_id, 'pos_id': 1, 'archives_id': list(occupants),
                           'exp': 400, 'liked_num': 0, 'give_furnitures': [],
                           'layout': {'temp_id': 0, 'furniture_pos_list': []}})
    home['dorm'] = home_rooms
    rich['dorms'] = rich_dorms
    values = {
        0: {'fresh_policy_version': 10},
        10503: {'timestamp': BASE_TS},
        14009: own,
        58001: home,
        58003: rich,
        58169: idol_overview,
    }
    return values, home, rich


def _stock_all_ingredients(home):
    all_ingredients = sorted({
        iid
        for recipe in v1_rules.RULES_DOCUMENT['recipes'].values()
        for iid in recipe['ingredients']
    })
    by_id = {row['id']: row for row in home.setdefault('ingredients', [])}
    for iid in all_ingredients:
        if iid in by_id:
            by_id[iid]['num'] = 500
        else:
            home['ingredients'].append({'id': iid, 'num': 500})
    balances = {iid: 500 for iid in all_ingredients}
    sources = {iid: 58001 for iid in all_ingredients}
    return balances, sources


def _adopt_working_human_canteen(values, balances, sources, *, hero_id=1084, timestamp=BASE_TS):
    business = canteen_business.Projector(values)
    # Assign a human hero to job 1 and place recipe 101 on menu via real _apply_human
    # so _human_state matches production invariants and produces work fatigue over time.
    job_intent = {
        'kind': 'canteen_human_job',
        'target_id': 4,
        'items': [],
        'timestamp': timestamp,
        'request': {'architecture_id': 4, 'type': 1, 'hero_id': hero_id},
    }
    business._apply_human(job_intent, values[14009], values, balances, sources)
    recipe_id = int(next(iter(v1_rules.RULES_DOCUMENT['recipes'])))
    menu_intent = {
        'kind': 'canteen_human_menu',
        'target_id': 4,
        'items': [],
        'timestamp': timestamp,
        'request': {'architecture_id': 4, 'sell_num': 50, 'food_id': recipe_id, 'type': 1},
    }
    business._apply_human(menu_intent, values[14009], business.replay_into(deepcopy(values)), balances, sources)
    return business


class CanteenMaintenanceV2Tests(unittest.TestCase):
    def test_public_hall_capacity_and_gamesetting_sha_pinned(self):
        self.assertEqual(skill_rules.PUBLIC_HALL_ID, 5)
        self.assertEqual(skill_rules.PUBLIC_HALL_CAPACITY, 5)
        self.assertEqual(skill_rules.RULES_DOCUMENT['settings']['dorm_lobby_hero_max'], [5])
        self.assertEqual(skill_rules.RULES_DOCUMENT['sources']['GameSetting'], GAMESETTING_SHA256)

        self.assertEqual(canteen_staff.PUBLIC_HALL_ID, 5)
        self.assertEqual(canteen_staff.PUBLIC_HALL_CAPACITY, 5)
        self.assertEqual(canteen_staff.RULES_DOCUMENT['public_hall_id'], 5)
        self.assertEqual(canteen_staff.RULES_DOCUMENT['public_hall_capacity'], 5)
        self.assertEqual(
            canteen_staff.RULES_DOCUMENT['public_hall_source_sha256'],
            {'BackHomeCfg': BACKHOMECFG_SHA256, 'GameSetting': GAMESETTING_SHA256},
        )

    def test_apply_canteen_occupancy_cap_4_to_5_full_5_no_backfill_and_private_room_preserved(self):
        # Withdrawal from canteen backfills into hall 5 from 4 -> 5 when not already occupied elsewhere
        # and handles omitted optional 'furnitures' cleanly.
        values, home, rich = _dorm_fixture(hall_occupants=(1039, 1049, 1095, 1053))
        home.pop('furnitures', None)
        projector = dorm.Projector(values)
        self.assertTrue(projector.apply_canteen_occupancy(home, rich, 1284, 9601))
        rendered = projector.render_into(deepcopy(values))
        self.assertEqual(rendered[58001]['dorm'][0]['archives_id'], [1039, 1049, 1095, 1053, 1084])

        # Hall is now full at 5: withdrawing another human stays idle without evicting existing 5.
        home['dorm'][0]['archives_id'] = [1039, 1049, 1095, 1053, 1084]
        rich['dorms'][0]['archives_id'] = [1039, 1049, 1095, 1053, 1084]
        before = deepcopy((home, rich, projector.__dict__))
        self.assertFalse(projector.apply_canteen_occupancy(home, rich, 1011, 9601))
        self.assertEqual((home, rich, projector.__dict__), before)

        # Assigning removes from hall 5 while preserving private room 6.
        pvalues, phome, prich = _dorm_fixture(
            hall_occupants=(1039, 1049, 1095, 1053, 1084),
            private_rooms={6: [1084]},
        )
        pproj = dorm.Projector(pvalues)
        self.assertTrue(pproj.apply_canteen_occupancy(phome, prich, 9601, 1284))
        rendered_after_assign = pproj.render_into(deepcopy(pvalues))
        rooms = {row['id']: row['archives_id'] for row in rendered_after_assign[58001]['dorm']}
        self.assertEqual(rooms[5], [1039, 1049, 1095, 1053])
        self.assertEqual(rooms[6], [1084])
        rich_rooms = {row['id']: row['archives_id'] for row in pproj._provider_updates[58003]['dorms']}
        self.assertEqual(rich_rooms[5], [1039, 1049, 1095, 1053])
        self.assertEqual(rich_rooms[6], [1084])
        # Withdrawing while occupied in private room 6 preserves private room 6 and does not duplicate into hall 5.
        after_home = rendered_after_assign[58001]
        after_rich = pproj._provider_updates[58003]
        self.assertFalse(pproj.apply_canteen_occupancy(after_home, after_rich, 1284, 9601))
        rooms_after = {row['id']: row['archives_id'] for row in pproj.render_into(deepcopy(pvalues))[58001]['dorm']}
        self.assertEqual(rooms_after[5], [1039, 1049, 1095, 1053])
        self.assertEqual(rooms_after[6], [1084])

    def test_apply_canteen_occupancy_multiple_forms_same_archive_and_unopened_hall(self):
        values, home, rich = _dorm_fixture(
            hall_occupants=(1039, 1049, 1095, 1053, 1084),
            private_rooms={6: [1084]},
        )
        projector = dorm.Projector(values)
        # Replacing 1084 with alternate form 1284 (same archive 1084) keeps single entry in hall 5.
        self.assertFalse(projector.apply_canteen_occupancy(home, rich, 1084, 1284))
        rendered = projector.render_into(deepcopy(values))
        rooms = {row['id']: row['archives_id'] for row in rendered[58001]['dorm']}
        self.assertEqual(rooms[5], [1039, 1049, 1095, 1053, 1084])
        self.assertEqual(rooms[6], [1084])

        # Replacing another form (1020 in hall -> 1284 in hall) updates hall without touching room 6.
        home2, rich2 = deepcopy(home), deepcopy(rich)
        home2['dorm'][0]['archives_id'] = [1039, 1049, 1095]
        rich2['dorms'][0]['archives_id'] = [1039, 1049, 1095]
        values2 = {**values, 58001: home2, 58003: rich2}
        proj2 = dorm.Projector(values2)
        self.assertTrue(proj2.apply_canteen_occupancy(home2, rich2, 1020, 1284))
        rendered2 = proj2.render_into(deepcopy(values2))
        self.assertEqual(rendered2[58001]['dorm'][0]['archives_id'], [1039, 1049, 1095, 1020])
        self.assertEqual(rendered2[58001]['dorm'][1]['archives_id'], [1084])

        # Unopened hall stays untouched without creating room 5.
        unopened_values, unopened_home, unopened_rich = _dorm_fixture(
            hall_occupants=(), private_rooms={6: [1084]}, open_hall=False,
        )
        unopened_proj = dorm.Projector(unopened_values)
        self.assertFalse(unopened_proj.apply_canteen_occupancy(unopened_home, unopened_rich, 1039, 9601))
        self.assertEqual([row['id'] for row in unopened_home['dorm']], [6])
        self.assertEqual([row['id'] for row in unopened_rich['dorms']], [6])

    def test_apply_canteen_occupancy_preserves_legacy_overcapacity_and_rejects_conflicts(self):
        legacy_six = [1039, 1049, 1095, 1053, 1011, 1084]
        values, home, rich = _dorm_fixture(hall_occupants=legacy_six)
        projector = dorm.Projector(values)
        # Reading / rendering never deletes legacy 6th occupant.
        self.assertEqual(
            projector.render_into(deepcopy(values))[58001]['dorm'][0]['archives_id'],
            legacy_six,
        )
        # Withdrawing another human when already >= capacity stays idle and keeps all 6.
        self.assertFalse(projector.apply_canteen_occupancy(home, rich, 1020, 9601))
        self.assertEqual(
            projector.render_into(deepcopy(values))[58001]['dorm'][0]['archives_id'],
            legacy_six,
        )
        # Assigning a hero currently in the over-capacity hall removes only that archive, preserving the remaining 5.
        self.assertTrue(projector.apply_canteen_occupancy(home, rich, 9601, 1284))
        rendered_after = projector.render_into(deepcopy(values))
        self.assertEqual(rendered_after[58001]['dorm'][0]['archives_id'], [1039, 1049, 1095, 1053, 1011])
        self.assertEqual(projector._provider_updates[58003]['dorms'][0]['archives_id'], [1039, 1049, 1095, 1053, 1011])

        # Invalid form ID or non-canteen NPC rejects cleanly.
        with self.assertRaises(ValueError):
            projector.apply_canteen_occupancy(home, rich, 999999, 9601)

        # Real conflicts reject atomically without mutating projector or home/rich.
        conflict_cases = (
            _dorm_fixture(hall_occupants=(), private_rooms={6: [1084, 1039]}),
            _dorm_fixture(hall_occupants=(), private_rooms={6: [1084], 7: [1084]}),
        )
        for bad_values, bad_home, bad_rich in conflict_cases:
            bad_proj = dorm.Projector(bad_values)
            snap = deepcopy((bad_home, bad_rich, bad_proj.__dict__))
            with self.assertRaises(ValueError):
                bad_proj.apply_canteen_occupancy(bad_home, bad_rich, 1084, 9601)
            self.assertEqual((bad_home, bad_rich, bad_proj.__dict__), snap)

        # Out-of-sync dorms vs dorm rejects atomically.
        sync_values, sync_home, sync_rich = _dorm_fixture(hall_occupants=(1039,))
        sync_rich['dorms'][0]['archives_id'] = [1049]
        sync_proj = dorm.Projector(sync_values)
        snap = deepcopy((sync_home, sync_rich, sync_proj.__dict__))
        with self.assertRaises(ValueError):
            sync_proj.apply_canteen_occupancy(sync_home, sync_rich, 1084, 9601)
        self.assertEqual((sync_home, sync_rich, sync_proj.__dict__), snap)

    def test_legacy_dorm_deploy_capacity_semantics_untouched(self):
        legacy_six = [1039, 1049, 1095, 1053, 1011, 1020]
        values, home, _ = _dorm_fixture(hall_occupants=legacy_six, private_rooms={6: []})
        del home['furnitures']
        projector = dorm.Projector(values)
        # Private deploy succeeds while hall 5 still keeps legacy 6 occupants untouched,
        # and hall 5 deploy under existing legacy rules is not altered by public_capacity=5.
        tx_private = dorm.make_transaction(58132, {'architecture_id': 6, 'hero_id': [1084]}, BASE_TS + 1)
        dorm.validate_intent(tx_private)
        projector.apply(tx_private, values[14009], values, {}, {})
        rendered = projector.render_into(deepcopy(values))
        rooms = {r['id']: r['archives_id'] for r in rendered[58001]['dorm']}
        self.assertEqual(rooms[5], legacy_six)
        self.assertEqual(rooms[6], [1084])

        values2, home2, _ = _dorm_fixture(hall_occupants=legacy_six)
        del home2['furnitures']
        projector2 = dorm.Projector(values2)
        tx_hall = dorm.make_transaction(58132, {'architecture_id': 5, 'hero_id': [1084]}, BASE_TS + 2)
        dorm.validate_intent(tx_hall)
        projector2.apply(tx_hall, values2[14009], values2, {}, {})
        self.assertEqual(
            projector2.render_into(deepcopy(values2))[58001]['dorm'][0]['archives_id'],
            [1039, 1049, 1095, 1053, 1011, 1020, 1084],
        )

    def test_observe_human_canteen_claim_preserves_checkpoint_recovery_state_and_avoids_double_deduct(self):
        values, home, _ = _dorm_fixture(hall_occupants=(1039,), private_rooms={6: [1084]})
        hero_row = next(row for row in home['backhome_hero'] if row['archives_id'] == 1084)
        hero_row['fatigue'] = 100
        fatigue_key = hero_row['hero_id']
        balances, sources = _stock_all_ingredients(home)
        business = _adopt_working_human_canteen(values, balances, sources, hero_id=1084, timestamp=BASE_TS)

        claim = canteen_claim.Projector(values)
        claim._fatigue[fatigue_key] = 100
        claim._recovery_state[1084] = {'anchor': BASE_TS - 300, 'carry': 4500}
        claim._feed[1084] = {'feed_times': 1, 'total_feed_times': 3}

        # Ordinary v1 (no _human_state) returns None cleanly.
        v1_business = canteen_business.Projector(values)
        self.assertIsNone(role_tx.observe_human_canteen_claim(
            BASE_TS + 3600, values, {canteen_business.REPLAY_KEY: v1_business}, balances, sources,
            values[14009],
        ))

        class UnrelatedSentinels:
            def __deepcopy__(self, memo):
                raise AssertionError('unrelated provider touched')
            def replay_into(self, *_args):
                raise AssertionError('unrelated provider replayed')
            def render_into(self, *_args):
                raise AssertionError('unrelated provider rendered')

        projectors = {
            canteen_business.REPLAY_KEY: business,
            canteen_claim.REPLAY_KEY: claim,
            dorm.REPLAY_KEY: dorm.Projector(values),
            13001: UnrelatedSentinels(),
            45001: UnrelatedSentinels(),
            61047: UnrelatedSentinels(),
            (10001, 'station'): UnrelatedSentinels(),
        }
        guarded_values = {**values, 13001: UnrelatedSentinels(), 61047: UnrelatedSentinels()}
        before_business = deepcopy(business.__dict__)
        before_claim = deepcopy(claim.__dict__)

        later = BASE_TS + 3600
        settled_one = role_tx.observe_human_canteen_claim(
            later, guarded_values, projectors, balances, sources, values[14009])
        settled_two = role_tx.observe_human_canteen_claim(
            later, guarded_values, projectors, balances, sources, values[14009])

        self.assertIsNotNone(settled_one)
        self.assertIsNotNone(settled_two)
        self.assertLess(settled_one._fatigue[fatigue_key], 100)
        self.assertEqual(settled_one._fatigue[fatigue_key], settled_two._fatigue[fatigue_key])
        # Preserved _recovery_state anchor/carry from checkpoint (never lost) and _feed intact before day boundary.
        self.assertEqual(settled_one._recovery_state[1084], {'anchor': BASE_TS - 300, 'carry': 4500})
        self.assertEqual(settled_one._feed.get(1084), {'feed_times': 1, 'total_feed_times': 3})
        # Also works when claim projector is absent before first claim mutation.
        no_claim_projectors = {k: v for k, v in projectors.items() if k != canteen_claim.REPLAY_KEY}
        settled_fresh_claim = role_tx.observe_human_canteen_claim(
            later, guarded_values, no_claim_projectors, balances, sources, values[14009])
        self.assertEqual(settled_fresh_claim._fatigue[fatigue_key], settled_one._fatigue[fatigue_key])
        # Checkpoint objects and clock untouched!
        self.assertEqual(business.__dict__, before_business)
        self.assertEqual(claim.__dict__, before_claim)

        # Crossing UTC+8 05:00 day boundary advances cycle day and clears feed_times on clone only.
        next_day = later + 86400
        settled_next_day = role_tx.observe_human_canteen_claim(
            next_day, guarded_values, projectors, balances, sources, values[14009])
        self.assertEqual(settled_next_day._feed.get(1084), {'feed_times': 0, 'total_feed_times': 3})
        self.assertEqual(claim._feed, before_claim['_feed'])

    def test_sqlite_maintenance_candidate_uses_settled_human_claim_and_never_touches_unrelated_or_history(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'canteen_maint_fixture'}; exec(compile(source, 'canteen_maint_fixture', 'exec'), ns)
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        ns['OUT'] = Path(temp.name)
        # The first observation must stay in the same canteen day and the last
        # must cross its 05:00 local reset, regardless of the host clock.
        t0 = int(datetime(2026, 11, 19, 4, tzinfo=timezone.utc).timestamp())
        ns['NOW'] = t0
        old_now = ns['auth'].NOW
        self.addCleanup(setattr, ns['auth'], 'NOW', old_now)
        ns['auth'].NOW = t0

        path, _, inputs, config = ns['prepare'](True)
        plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
        plan._clock = lambda: t0
        self.addCleanup(plan._settings_store.close)
        game, _ = ns['auth'].authenticate(plan, session)
        init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)

        # Pick an unlocked archive hero already present in starter seed 14009 / 58001.
        candidate = plan._settings_store.snapshot()
        seed_values = deepcopy(plan._role_replay_values(candidate, t0))
        home_by_archive = {row['archives_id']: row for row in seed_values[58001]['backhome_hero']}
        starter_hero = next(
            row['hero_base_info']['id']
            for row in seed_values[14009]['hero_info_list']
            if row.get('unlock') == 1 and canteen_staff._FORM_ARCHIVE.get(row['hero_base_info']['id']) in home_by_archive
        )
        starter_archive = canteen_staff._FORM_ARCHIVE[starter_hero]
        fatigue_key = home_by_archive[starter_archive]['hero_id']

        role_state = plan._sqlite_runtime.role_state
        all_ingredients = sorted({
            iid
            for recipe in v1_rules.RULES_DOCUMENT['recipes'].values()
            for iid in recipe['ingredients']
        })
        for iid in all_ingredients:
            role_state['balances'][iid] = 500
            role_state['sources'][iid] = 58001
        seed_values[10503] = {'timestamp': t0}
        if 58169 in role_state['gear_projectors']:
            seed_values[58169] = deepcopy(role_state['gear_projectors'][58169]._provider)
        business = _adopt_working_human_canteen(
            seed_values, dict(role_state['balances']), dict(role_state['sources']),
            hero_id=starter_hero, timestamp=t0,
        )
        claim = canteen_claim.Projector(seed_values)
        claim._fatigue[fatigue_key] = 100
        claim._recovery_state[starter_archive] = {'anchor': t0 - 300, 'carry': 4500}
        claim._feed[starter_archive] = {'feed_times': 1, 'total_feed_times': 3}

        class NoCopyProvider:
            def __deepcopy__(self, memo):
                raise AssertionError('unrelated SQL provider graph copied')

        class UnrelatedSQLSentinel:
            _command = 61047
            _provider = NoCopyProvider()
            _guard_strict = False
            def __init__(self):
                self._called_in_observe = False
            def __deepcopy__(self, memo):
                if self._guard_strict:
                    raise AssertionError('unrelated SQL projector copied by observe_human_canteen_claim')
                clone = UnrelatedSQLSentinel()
                clone._guard_strict = self._guard_strict
                return clone
            def replay_into(self, *_args):
                if self._guard_strict:
                    raise AssertionError('unrelated SQL projector replayed by observe_human_canteen_claim')
            def render_into(self, *_args):
                raise AssertionError('unrelated SQL projector rendered')

        sentinel_proj = UnrelatedSQLSentinel()
        role_state['gear_projectors'][canteen_business.REPLAY_KEY] = business
        role_state['gear_projectors'][canteen_claim.REPLAY_KEY] = claim
        role_state['gear_projectors'][61047] = sentinel_proj

        snap_before_business = deepcopy(business.__dict__)
        snap_before_claim = deepcopy(claim.__dict__)
        store = plan._settings_store
        observed = []
        observe_calls = []
        orig_recovery_intents = canteen_claim.recovery_intents
        orig_observe = role_tx.observe_human_canteen_claim

        def spy_observe(obs_now, base_vals, projs, bal, src, own):
            observe_calls.append(obs_now)
            sentinel_proj._guard_strict = True
            try:
                return orig_observe(obs_now, base_vals, projs, bal, src, own)
            finally:
                sentinel_proj._guard_strict = False

        def spy_recovery_intents(proj, own, vals, req_now, *, boundary=False):
            observed.append((
                proj._fatigue.get(fatigue_key),
                deepcopy(proj._recovery_state.get(starter_archive)),
                dict(proj._feed),
            ))
            return orig_recovery_intents(proj, own, vals, req_now, boundary=boundary)

        later = t0 + 3600
        next_day = later + 86400
        plan._clock = lambda: later

        with patch.object(HistoryView, '__iter__', side_effect=AssertionError('history scan')), \
             patch.object(role_tx, 'observe_human_canteen_claim', side_effect=spy_observe), \
             patch.object(canteen_claim, 'recovery_intents', side_effect=spy_recovery_intents):
            token1 = {'candidate': store.snapshot()}
            store._canteen_maintenance_candidate(token1, later, 58132)
            token2 = {'candidate': store.snapshot()}
            store._canteen_maintenance_candidate(token2, later, 58132)
            plan._clock = lambda: next_day
            token3 = {'candidate': store.snapshot()}
            store._canteen_maintenance_candidate(token3, next_day, 58132)
            self.assertEqual(business.__dict__, snap_before_business)
            # Switching checkpoint projector back to v1 (_human_state=None) leaves ordinary v1 fallback intact.
            business._human_state = None
            token4 = {'candidate': store.snapshot()}
            store._canteen_maintenance_candidate(token4, next_day, 58132)

        self.assertEqual(observe_calls, [later, later, next_day, next_day])
        self.assertEqual(len(observed), 4)
        # Candidate uses settled post-work deducted fatigue (< 100), preserves _recovery_state anchor/carry,
        # resets feed_times across day boundary on clone, and does not double-deduct across repeated calls!
        self.assertLess(observed[0][0], 100)
        self.assertEqual(observed[0][0], observed[1][0])
        self.assertEqual(observed[0][1], {'anchor': t0 - 300, 'carry': 4500})
        self.assertEqual(observed[1][1], {'anchor': t0 - 300, 'carry': 4500})
        self.assertEqual(observed[0][2][starter_archive]['feed_times'], 1)
        self.assertEqual(observed[2][2][starter_archive], {'feed_times': 0, 'total_feed_times': 3})
        # Fourth call ran with v1 fallback (_human_state=None) -> saw checkpoint fatigue=100 directly!
        self.assertEqual(observed[3][0], 100)
        # Checkpoint claim remains unmutated at original t0 fatigue=100 & feed_times=1!
        self.assertEqual(claim.__dict__, snap_before_claim)
        self.assertEqual({k: v for k, v in business.__dict__.items() if k != '_human_state'},
                         {k: v for k, v in snap_before_business.items() if k != '_human_state'})


if __name__ == '__main__':
    unittest.main()
