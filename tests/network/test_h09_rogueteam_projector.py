from contextlib import ExitStack, contextmanager
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import random
import sqlite3
import time
import unittest
from unittest.mock import patch

from tests.network import test_h09_rogueteam_point_rules as point_fixtures
from v5_server.business import h06_session
from v5_server.business import h07_gear_rpc as gear_rpc
from v5_server.business import h08_item_grant_rules as grant_rules
from v5_server.business import h08_rogue_collection as rogue_collection
from v5_server.business import h09_rogueteam_intents as intents
from v5_server.business import h09_rogueteam_outside as outside
from v5_server.business import h09_rogueteam_point_rules as point_rules
from v5_server.business import h09_rogueteam_progression as progression
from v5_server.business import h09_rogueteam_projector as projector
from v5_server.business import h09_rogueteam_random as rogue_random
from v5_server.network.codec import Codec

SAVE_ID = '11111111-1111-4abc-8def-111111111111'
OTHER_SAVE_ID = '22222222-2222-4abc-8def-222222222222'
NOW = 1_800_000_000
LEGACY_NINE = list(range(110101, 110110))
ALL_SIXTY = list(range(110101, 110161))


def _canonical_sha256(document):
    payload = json.dumps(
        document,
        sort_keys=True,
        separators=(',', ':'),
        ensure_ascii=True,
        allow_nan=False,
    )
    return sha256(payload.encode('ascii')).hexdigest()


def _activity_row(*, activity_id=1101, state=1, start_time=NOW - 100, stop_time=NOW + 3600):
    return {
        'activity_id': activity_id,
        'start_time': start_time,
        'stop_time': stop_time,
        'state': state,
        'theme': 0,
        'template': 0,
        'sub_activity_id_list': [],
    }


def _build_env(*, fresh=True, item70=0, item71=0, indexed_points=None,
               raw88305=None, raw88309=None, activity=True):
    own = deepcopy(point_fixtures._own())
    values = deepcopy(point_fixtures._values())
    values[15009]['currency_list'].extend([
        {'id': 70, 'num': item70, 'time_valid': 0},
        {'id': 71, 'num': item71, 'time_valid': 0},
    ])
    if activity is True:
        values[11001] = {'activity_list': [_activity_row()]}
    elif activity is not False:
        values[11001] = activity
    values[-88] = {
        'version': 1,
        'save_id': SAVE_ID,
        'indexed_points': [] if indexed_points is None else list(indexed_points),
    }
    if fresh:
        values[0] = {'fresh_policy_version': 10}
    if raw88305 is not None:
        values[88305] = deepcopy(raw88305)
    if raw88309 is not None:
        values[88309] = deepcopy(raw88309)

    balances = {1: 0, 2: 0, 70: item70, 71: item71}
    sources = {1: 15009, 2: 15009, 70: 15009, 71: 15009}
    values = gear_rpc.preview_values_with_balances(values, balances, sources)
    return own, values, balances, sources


@contextmanager
def _forbid_clock_db_and_rng():
    with ExitStack() as stack:
        stack.enter_context(patch.object(
            rogue_random, 'SystemRandom',
            side_effect=AssertionError('RNG forbidden'),
        ))
        stack.enter_context(patch.object(
            random, 'SystemRandom',
            side_effect=AssertionError('SystemRandom forbidden'),
        ))
        stack.enter_context(patch.object(
            sqlite3, 'connect',
            side_effect=AssertionError('SQL forbidden'),
        ))
        stack.enter_context(patch.object(
            time, 'time',
            side_effect=AssertionError('clock forbidden'),
        ))
        stack.enter_context(patch.object(
            time, 'monotonic',
            side_effect=AssertionError('monotonic clock forbidden'),
        ))
        yield


class RogueTeamProjectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema_path = (Path(__file__).resolve().parents[2]
                       / 'v5_server/artifacts/app307-resource321-static/schema.json')
        cls.codec = Codec(schema_path.read_bytes(), h06_session.SCHEMA_SHA256)

    def test_module_metadata_hashes_seven_attrs_and_strict_adoption_guards(self):
        self.assertEqual(projector.PROVIDER_COMMAND, 88305)
        self.assertEqual(projector.REPLAY_KEY, (88305, 'rogueteam-v1'))
        self.assertEqual(projector.TRANSACTION_KINDS, frozenset({'rogueteam_v1'}))
        self.assertEqual(projector.RPC_SPECS, {})
        self.assertEqual(projector.DEPENDENCY_PROVIDER_COMMANDS,
                         (88309, 11001, 15009, 17009, 28001, 32009, 53001))
        self.assertEqual(projector.EXTRA_PROVIDER_COMMANDS, (32009,))
        self.assertTrue(projector.NO_TASK_EFFECT)
        self.assertTrue(projector.RENDER_LAST)

        file_sha = sha256(Path(projector.__file__).read_bytes()).hexdigest()
        self.assertEqual(projector.RULES_SHA256, _canonical_sha256(projector.RULES_DOCUMENT))
        self.assertNotEqual(projector.RULES_SHA256, file_sha)
        self.assertEqual(projector.RULES_DOCUMENT['intents_rules_sha256'], intents.RULES_SHA256)
        self.assertEqual(projector.RULES_DOCUMENT['outside_rules_sha256'], outside.RULES_SHA256)
        self.assertEqual(projector.RULES_DOCUMENT['progression_rules_sha256'], progression.RULES_SHA256)
        self.assertEqual(projector.RULES_DOCUMENT['point_rules_sha256'], point_rules.RULES_SHA256)
        self.assertEqual(projector.RULES_DOCUMENT['item_grant_rules_sha256'], grant_rules.RULES_SHA256)

        own, values, balances, sources = _build_env(fresh=True)
        with _forbid_clock_db_and_rng():
            proj = projector.Projector(values)
            self.assertEqual(set(proj.__dict__), {
                '_provider', '_points_provider', '_fresh',
                '_state', '_provider_updates', '_effects', '_changed',
            })
            self.assertEqual(projector.allowed_targets(values), {'rogueteam_v1': {100001}})
            # Fresh render with _state=None must not fabricate raw 88305/88309.
            rendered_fresh = proj.render_into({})
            self.assertEqual(rendered_fresh, {})

        # Partial or incompatible legacy providers can construct & render raw on read,
        # while allowed_targets is empty and current/make_intent reject mutation.
        partial_raw = {'template_id': 100001, 'difficult': 2, 'last_id': 9, 'legacy_extra': 1}
        _, partial_values, partial_bal, partial_src = _build_env(fresh=False, raw88305=partial_raw)
        self.assertEqual(projector.allowed_targets(partial_values), {'rogueteam_v1': set()})
        partial_proj = projector.Projector(partial_values)
        self.assertEqual(partial_proj.render_into({}).get(88305), partial_raw)
        with self.assertRaises(ValueError):
            partial_proj.current(partial_values, partial_bal, partial_src, NOW, own=own)
        with self.assertRaises(ValueError):
            projector.make_intent(
                partial_proj, 'technology', {'template_id': 100001, 'tree_id': 10101},
                NOW, own, partial_values, partial_bal, partial_src,
            )
        self.assertEqual(partial_proj._provider, partial_raw)

        # Non-fresh save with both providers missing fails immediately.
        _, non_fresh_values, _, _ = _build_env(fresh=False)
        self.assertEqual(projector.allowed_targets(non_fresh_values), {'rogueteam_v1': set()})
        with self.assertRaisesRegex(ValueError, 'provider-unavailable'):
            projector.Projector(non_fresh_values)

    def test_all_28_technology_upgrades_total_204_and_duplicate_no_debit(self):
        own, values, balances, sources = _build_env(fresh=True, item70=0, item71=204, activity=False)
        with _forbid_clock_db_and_rng():
            proj = projector.Projector(values)
            for idx, node_id in enumerate(sorted(progression.NODE_IDS)):
                ts = NOW + idx
                values = gear_rpc.preview_values_with_balances(values, balances, sources)
                tx = projector.make_intent(
                    proj, 'technology', {'template_id': 100001, 'tree_id': node_id},
                    ts, own, values, balances, sources,
                )
                result_items = proj.apply(tx, own, values, balances, sources)
                self.assertEqual(result_items, [])
                self.assertTrue(proj._changed)
                self.assertEqual(proj._provider_updates, {})

            self.assertEqual(balances[71], 0)
            self.assertEqual(sources[71], 15009)
            state_dto = proj.private_state_dto()
            self.assertEqual(state_dto['revision'], 28)
            self.assertEqual(state_dto['last_time'], NOW + 27)
            self.assertEqual(state_dto['outside']['unlocked_tech'], sorted(progression.NODE_IDS))

            # Cold JSON state validates cleanly via intents.validate_state.
            intents.validate_state(json.loads(json.dumps(state_dto)))

            # Duplicate technology succeeds with changed=False, cost=0, revision/time unchanged.
            values = gear_rpc.preview_values_with_balances(values, balances, sources)
            dup_tx = projector.make_intent(
                proj, 'technology', {'template_id': 100001, 'tree_id': 10101},
                NOW + 999, own, values, balances, sources,
            )
            dup_items = proj.apply(dup_tx, own, values, balances, sources)
            self.assertEqual(dup_items, [])
            resp_dto = proj.private_response_dto()
            self.assertFalse(resp_dto['changed'])
            self.assertEqual(resp_dto['effects']['costs'], [])
            self.assertEqual(resp_dto['effects']['items'], [])
            self.assertEqual(resp_dto['effects']['notifications'], [])
            self.assertEqual(resp_dto['effects']['provider_commands'], [88305])
            self.assertEqual(resp_dto['state'], state_dto)
            self.assertEqual(balances[71], 0)

            rendered = proj.render_into({})
            self.codec.decode('p88_pb.sc_88305', self.codec.encode('p88_pb.sc_88305', rendered[88305]))
            self.codec.decode('p88_pb.sc_88309', self.codec.encode('p88_pb.sc_88309', rendered[88309]))

    def test_full_60_point_claim_at_2100_grants_real_wallet_and_32009_profile_with_codec(self):
        own, values, balances, sources = _build_env(fresh=True, item70=2100, item71=55)
        with _forbid_clock_db_and_rng():
            proj = projector.Projector(values)
            tx = projector.make_intent(
                proj, 'point_claim', {'point_reward_id_list': list(ALL_SIXTY)},
                NOW, own, values, balances, sources,
            )
            applied_items = proj.apply(tx, own, values, balances, sources)

        expected_items = [
            {'id': 1, 'num': 3000},
            {'id': 2, 'num': 900000},
            {'id': 2916, 'num': 1},
            {'id': 8015, 'num': 1},
            {'id': 9011, 'num': 1},
            {'id': 40104, 'num': 105},
            {'id': 40603, 'num': 320},
            {'id': 91001, 'num': 1},
            {'id': 91002, 'num': 1},
            {'id': 91003, 'num': 1},
            {'id': 2200011, 'num': 1},
        ]
        self.assertEqual(applied_items, expected_items)
        self.assertEqual(balances[70], 2100)
        self.assertEqual(balances[71], 55)
        self.assertEqual(balances[1], 3000)
        self.assertEqual(balances[2], 900000)
        self.assertEqual(balances[40104], 105)
        self.assertEqual(balances[40603], 320)
        self.assertEqual(balances[91001], 1)
        self.assertEqual(balances[91002], 1)
        self.assertEqual(balances[91003], 1)
        for pid, expected_source in ((1, 15009), (2, 15009), (70, 15009), (71, 15009),
                                     (40104, 17009), (40603, 17009), (91001, 17009),
                                     (91002, 17009), (91003, 17009)):
            self.assertEqual(sources[pid], expected_source)
        for profile_id in (2916, 8015, 9011, 2200011):
            self.assertNotIn(profile_id, balances)
            self.assertNotIn(profile_id, sources)

        # Profile updates only contain 32009 and are never published via render_into of 88305/88309.
        self.assertEqual(set(proj._provider_updates), {32009})
        profile_32009 = proj._provider_updates[32009]
        self.assertEqual(profile_32009['icon_frame_list'], [{'id': 2916, 'lasted_time': 0, 'obtain_time': NOW}])
        self.assertEqual(profile_32009['information_background_list'], [{'id': 8015, 'lasted_time': 0, 'obtain_time': NOW}])
        self.assertEqual(profile_32009['chat_bubble_list'], [{'id': 9011, 'lasted_time': 0, 'obtain_time': NOW}])
        self.assertEqual(profile_32009['icon_list'], [{'id': 2200011, 'lasted_time': 0, 'obtain_time': NOW}])

        resp = proj.private_response_dto()
        self.assertTrue(resp['changed'])
        self.assertEqual(set(resp['effects']), {
            'action', 'changed', 'costs', 'rewards', 'point_receipts',
            'provider_commands', 'response', 'items', 'notifications',
        })
        self.assertEqual(resp['effects']['items'], expected_items)
        self.assertEqual(resp['effects']['point_receipts'], ALL_SIXTY)
        self.assertEqual(len(resp['effects']['notifications']), 1)

        # Real wire codec verification on 88305, 88309, 32009, 17023, and 11001.
        rendered = proj.render_into({})
        self.assertNotIn(32009, rendered)
        projectors = {88305: proj}
        gear_rpc.accept_provider_updates(projector, proj, projectors)
        self.assertIn(32009, projectors)
        replayed_all = gear_rpc.replay_provider_values(values, projectors)
        self.assertEqual(replayed_all[32009], profile_32009)
        for cmd, msg_name, payload in (
            (88305, 'p88_pb.sc_88305', rendered[88305]),
            (88309, 'p88_pb.sc_88309', rendered[88309]),
            (32009, 'p32_pb.sc_32009', profile_32009),
            (11001, 'p11_pb.sc_11001', values[11001]),
        ):
            decoded = self.codec.decode(msg_name, self.codec.encode(msg_name, payload))
            self.assertIsInstance(decoded, dict, f'codec roundtrip failed for {cmd}')
        cmd_note, msg_note, body_note = resp['effects']['notifications'][0]
        self.assertEqual((cmd_note, msg_note), (17023, 'p17_pb.sc_17023'))
        self.assertEqual(
            [row['id'] for row in self.codec.decode(msg_note, self.codec.encode(msg_note, body_note))['normal_items']],
            [2916, 8015, 9011, 2200011],
        )

    def test_preview_isolation_and_zero_mutation_on_wallet_profile_activity_and_index_failures(self):
        own, values, balances, sources = _build_env(fresh=True, item70=2100, item71=50)
        proj = projector.Projector(values)
        claim_tx = projector.make_intent(
            proj, 'point_claim', {'point_reward_id_list': [110135]},
            NOW, own, values, balances, sources,
        )
        tech_tx = projector.make_intent(
            proj, 'technology', {'template_id': 100001, 'tree_id': 10101},
            NOW, own, values, balances, sources,
        )

        # Preview does not mutate self, own, values, balances, or sources.
        snap = deepcopy((proj.__dict__, own, values, balances, sources))
        trial, next_bal, next_src = proj.preview(claim_tx, own, values, balances, sources)
        self.assertIsNot(trial, proj)
        self.assertEqual((proj.__dict__, own, values, balances, sources), snap)
        self.assertEqual(next_bal[1], 0)
        self.assertIn(32009, trial._provider_updates)
        self.assertIsNone(proj.private_state_dto())

        # Failure scenarios (profile, sources, negatives, overflow, inactive 11001, duplicate index):
        # all reject with zero prefix mutation.
        def _check_fail(tx_obj, mutator):
            p_copy = deepcopy(proj)
            o_copy, v_copy, b_copy, s_copy = deepcopy((own, values, balances, sources))
            mutator(o_copy, v_copy, b_copy, s_copy)
            before_state = deepcopy((p_copy.__dict__, o_copy, v_copy, b_copy, s_copy))
            with self.assertRaises(ValueError):
                p_copy.apply(tx_obj, o_copy, v_copy, b_copy, s_copy)
            self.assertEqual((p_copy.__dict__, o_copy, v_copy, b_copy, s_copy), before_state)

        # 1. Missing/corrupted 32009 profile on profile-granting tier 110135.
        _check_fail(claim_tx, lambda o, v, b, s: v.pop(32009))
        _check_fail(claim_tx, lambda o, v, b, s: v[32009].__setitem__('icon_frame_list', [{'id': 2916, 'lasted_time': 0}, {'id': 2916, 'lasted_time': 0}]))

        # 2. Wallet source / membership / duplicate / expiring / conflict / desync / negative.
        _check_fail(tech_tx, lambda o, v, b, s: s.__setitem__(71, 17009))
        _check_fail(tech_tx, lambda o, v, b, s: s.pop(71))
        _check_fail(tech_tx, lambda o, v, b, s: b.pop(71))
        _check_fail(tech_tx, lambda o, v, b, s: b.__setitem__(71, -1))
        _check_fail(tech_tx, lambda o, v, b, s: v[15009]['currency_list'].append({'id': 71, 'num': 50, 'time_valid': 0}))
        _check_fail(tech_tx, lambda o, v, b, s: v[15009]['currency_list'].__setitem__(-1, {'id': 71, 'num': 50, 'time_valid': NOW + 10}))
        _check_fail(tech_tx, lambda o, v, b, s: v[17009]['material_list'].append({'id': 71, 'num': 50}))
        _check_fail(tech_tx, lambda o, v, b, s: (b.clear(), s.clear()))  # non-zero 70/71 in 15009 missing from balances

        # Aliased balances and sources must reject.
        with self.assertRaisesRegex(ValueError, 'wallet-source'):
            proj.apply(tech_tx, own, values, balances, balances)

        # 3. 15009 and 17009 wire overflow on rewards.
        claim_cur_tx = projector.make_intent(
            proj, 'point_claim', {'point_reward_id_list': [110103]},
            NOW, own, values, balances, sources,
        )
        _check_fail(claim_cur_tx, lambda o, v, b, s: (
            b.__setitem__(1, 0x7fffffff),
            v[15009]['currency_list'][0].__setitem__('num', 0x7fffffff),
        ))
        claim_mat_tx = projector.make_intent(
            proj, 'point_claim', {'point_reward_id_list': [110102]},
            NOW, own, values, balances, sources,
        )
        _check_fail(claim_mat_tx, lambda o, v, b, s: (
            b.__setitem__(40603, 0xffffffff),
            s.__setitem__(40603, 17009),
            next(r for r in v[17009]['material_list'] if r['id'] == 40603).__setitem__('num', 0xffffffff),
        ))

        # 4. 11001 activity inactive / missing / duplicate / out-of-window / bad scalar.
        _check_fail(claim_cur_tx, lambda o, v, b, s: v.pop(11001))
        _check_fail(claim_cur_tx, lambda o, v, b, s: v[11001]['activity_list'].clear())
        _check_fail(claim_cur_tx, lambda o, v, b, s: v[11001]['activity_list'].append(_activity_row()))
        _check_fail(claim_cur_tx, lambda o, v, b, s: v[11001]['activity_list'][0].__setitem__('state', 0))
        _check_fail(claim_cur_tx, lambda o, v, b, s: v[11001]['activity_list'][0].__setitem__('state', True))
        _check_fail(claim_cur_tx, lambda o, v, b, s: v[11001]['activity_list'][0].__setitem__('start_time', NOW + 1))
        _check_fail(claim_cur_tx, lambda o, v, b, s: v[11001]['activity_list'][0].__setitem__('stop_time', NOW))

        # stop_time == 0 means open-ended; succeeds.
        open_values = deepcopy(values)
        open_values[11001]['activity_list'][0]['stop_time'] = 0
        self.assertEqual(
            projector.Projector(open_values).apply(claim_cur_tx, own, open_values, deepcopy(balances), deepcopy(sources)),
            [{'id': 1, 'num': 200}],
        )

        # 5. indexed_points duplicate rejects point_claim; material source conflict rejects;
        # private DTOs and render_into outputs are isolated deep copies.
        _check_fail(claim_cur_tx, lambda o, v, b, s: v[-88].__setitem__('indexed_points', [110103]))
        _check_fail(claim_mat_tx, lambda o, v, b, s: s.__setitem__(40603, 15009))
        _check_fail(claim_mat_tx, lambda o, v, b, s: v[15009]['currency_list'].append({'id': 40603, 'num': 0, 'time_valid': 0}))

        # DTO & render isolation.
        iso_proj = projector.Projector(values)
        iso_proj.apply(claim_tx, own, values, deepcopy(balances), deepcopy(sources))
        s_dto = iso_proj.private_state_dto()
        r_dto = iso_proj.private_response_dto()
        rend = iso_proj.render_into({})
        s_dto['outside']['point_claims'].append(110160)
        r_dto['effects']['items'].append({'id': 1, 'num': 1})
        rend[88305]['tree_list'].append(99999)
        self.assertEqual(iso_proj.private_state_dto()['outside']['point_claims'], [110135])
        self.assertEqual(iso_proj.private_response_dto()['effects']['items'], [{'id': 2916, 'num': 1}])
        self.assertEqual(iso_proj.render_into({})[88305]['tree_list'], [])

    def test_cross_save_context_legacy_nine_flags_and_envelope_validation(self):
        raw88305 = {'template_id': 100001, 'difficult': 2, 'last_id': 4}
        raw88309 = {'template_id': 100001, 'point': 315, 'reward_list': list(LEGACY_NINE)}
        own, values, balances, sources = _build_env(
            fresh=False, item70=2100, item71=50,
            raw88305=raw88305, raw88309=raw88309,
        )
        proj = projector.Projector(values)

        # Legacy 9 full flags 110101..110109 cannot be claimed again even with high item70.
        for bad_ids in ([110101], [110109], [110109, 110110]):
            with self.assertRaisesRegex(ValueError, 'already-claimed'):
                projector.make_intent(
                    proj, 'point_claim', {'point_reward_id_list': bad_ids},
                    NOW, own, values, balances, sources,
                )

        # Claiming 110110 succeeds; points stay 315 and legacy_active + difficult=2 preserved.
        tx = projector.make_intent(
            proj, 'point_claim', {'point_reward_id_list': [110110]},
            NOW, own, values, balances, sources,
        )
        items = proj.apply(tx, own, values, balances, sources)
        self.assertEqual(items, [{'id': 91001, 'num': 1}])
        self.assertEqual(proj.private_state_dto()['outside']['points'], 315)
        self.assertTrue(proj.private_state_dto()['outside']['legacy_active'])
        rendered = proj.render_into({})
        self.assertEqual(rendered[88305]['difficult'], 2)
        self.assertEqual(rendered[88309], {'template_id': 100001, 'point': 315, 'reward_list': LEGACY_NINE + [110110]})

        # Cross-save context -88 mismatch rejects both replay and current.
        cross_values = deepcopy(values)
        cross_values[-88]['save_id'] = OTHER_SAVE_ID
        with self.assertRaisesRegex(ValueError, 'save-mismatch'):
            proj.current(cross_values, balances, sources, NOW + 1, own=own)
        with self.assertRaises(ValueError):
            proj.apply(tx, own, cross_values, balances, sources)

        # Invalid -88 shapes reject.
        for bad_ctx in (
            None,
            {'version': 2, 'save_id': SAVE_ID, 'indexed_points': []},
            {'version': 1, 'save_id': SAVE_ID, 'indexed_points': [9]},
            {'version': 1, 'save_id': SAVE_ID, 'indexed_points': [True]},
            {'version': 1, 'save_id': SAVE_ID, 'indexed_points': [110101, 110101]},
            {'version': 1, 'save_id': SAVE_ID, 'indexed_points': [], 'extra': 1},
        ):
            bad_values = deepcopy(values)
            bad_values[-88] = bad_ctx
            with self.assertRaises(ValueError):
                proj.current(bad_values, balances, sources, NOW + 1, own=own)

        # Envelope validation rejects tampered kind/target_id/items/timestamp/policy/tape.
        file_sha = sha256(Path(projector.__file__).read_bytes()).hexdigest()
        for mutator in (
            lambda t: t.__setitem__('kind', 'polyhedron_v1'),
            lambda t: t.__setitem__('target_id', 100002),
            lambda t: t.__setitem__('items', [{'id': 1, 'num': 1}]),
            lambda t: t.__setitem__('timestamp', NOW + 1),
            lambda t: t['request']['intent'].__setitem__('policy', file_sha),
            lambda t: t['request']['intent'].__setitem__('random_tape', [[file_sha, 2, 0]]),
            lambda t: t['request']['intent'].__setitem__('extra', 1),
        ):
            bad_tx = deepcopy(tx)
            mutator(bad_tx)
            with self.assertRaises(ValueError):
                projector.validate_intent(bad_tx)

    def test_render_merges_rogue_collection_views_without_storing_duplicate_view_set(self):
        raw88305 = outside.render_outside(outside.fresh_outside(SAVE_ID), None)
        raw88309 = outside.render_points(outside.fresh_outside(SAVE_ID))
        own, values, balances, sources = _build_env(
            fresh=False, item70=0, item71=10,
            raw88305=raw88305, raw88309=raw88309,
        )
        proj = projector.Projector(values)
        view_proj = rogue_collection.Projector(values)

        tech_tx = projector.make_intent(
            proj, 'technology', {'template_id': 100001, 'tree_id': 10101},
            NOW, own, values, balances, sources,
        )
        proj.apply(tech_tx, own, values, balances, sources)

        # Mark relic 1310001 viewed via existing h08_rogue_collection.
        view_values = proj.render_into(deepcopy(values))
        view_tx = rogue_collection.make_transaction_from_seed(
            88312, {'template_id': 100001, 'colllection_id': [1310001], 'type': 3},
            NOW, view_values,
        )
        self.assertIsNotNone(view_tx)
        view_proj.apply(view_tx, own, view_values, balances, sources)

        # Replay view_proj before proj AND proj before view_proj: both preserve view_collection and tech.
        for ordered in (
            {'view': view_proj, 88305: proj},
            {88305: proj, 'view': view_proj},
        ):
            replayed = gear_rpc.replay_provider_values(values, ordered)
            self.assertEqual(replayed[88305]['view_collection'], [1310001])
            self.assertEqual(replayed[88305]['tree_list'], [10101])
            self.codec.decode('p88_pb.sc_88305', self.codec.encode('p88_pb.sc_88305', replayed[88305]))
            self.codec.decode('p88_pb.sc_88309', self.codec.encode('p88_pb.sc_88309', replayed[88309]))
        self.assertNotIn('view_collection', proj.private_state_dto()['outside'])

        # Subsequent technology action resets _provider_updates so prior 32009 grants are not re-published.
        own2, values2, bal2, src2 = _build_env(fresh=True, item70=1225, item71=10)
        proj2 = projector.Projector(values2)
        claim_tx2 = projector.make_intent(
            proj2, 'point_claim', {'point_reward_id_list': [110135]},
            NOW, own2, values2, bal2, src2,
        )
        proj2.apply(claim_tx2, own2, values2, bal2, src2)
        self.assertIn(32009, proj2._provider_updates)
        values2[32009] = deepcopy(proj2._provider_updates[32009])
        values2 = gear_rpc.preview_values_with_balances(values2, bal2, src2)
        tech_tx2 = projector.make_intent(
            proj2, 'technology', {'template_id': 100001, 'tree_id': 10101},
            NOW + 1, own2, values2, bal2, src2,
        )
        proj2.apply(tech_tx2, own2, values2, bal2, src2)
        self.assertEqual(proj2._provider_updates, {})


if __name__ == '__main__':
    unittest.main()
