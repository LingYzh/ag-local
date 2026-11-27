"""Narrow APC 5.0.3 local compatibility tests for frozen RogueTeam option gaps."""
from copy import deepcopy
import hashlib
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

from tests.network.test_h09_rogueteam_events import (
    _floor_choices,
    _json_cold_roundtrip,
    _start_run,
    _unowned_treasures_by_tier,
    _win_battle,
)

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
_EVENT_DATA_PATH = os.path.join(_REPO_ROOT, 'v5_server', 'business', 'h09_rogueteam_event_data.py')
_SCHEMA_PATH = os.path.join(_REPO_ROOT, 'v5_server', 'artifacts', 'app307-resource321-static', 'schema.json')
_EVENT_DATA_SHA256 = '67eff9bb12c82f2e8b20edecc65940d56e2d1c5387cafb2b8781302df3cd8a8e'
_EXPECTED_BINDINGS = {
    100901: (307101, 1310023),
    100902: (308101, 1310028),
    100911: (308101, 1310028),
    100921: (307101, 1310023),
    100932: (305201, 1310021),
    101001: (310101, 1310027),
    101101: (311101, 1310005),
    101401: (315101, 1310056),
    101501: (316101, 1310025),
    311001: (317101, 1310021),
    311011: (317101, 1310021),
    600211: (312101, 1330001),
}


def _forbid_rng(*_args, **_kwargs):
    raise AssertionError('RNG must not run during pure event replay')


class _NoRng:
    def choice(self, *_args, **_kwargs):
        return _forbid_rng()

    def sample(self, *_args, **_kwargs):
        return _forbid_rng()


def _load_codec():
    with open(_SCHEMA_PATH, 'rb') as stream:
        raw = stream.read()
    return Codec(raw, hashlib.sha256(raw).hexdigest())


class RogueTeamLocalBindingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = _load_codec()

    def test_exact_twelve_bindings_keep_frozen_missing_rows_and_event_data_hash(self):
        self.assertEqual(rules.OPTION_MISSING_EFFECT_RELIC_BINDINGS, _EXPECTED_BINDINGS)
        self.assertEqual(ed.MISSING_EFFECT_IDS, frozenset(pair[0] for pair in _EXPECTED_BINDINGS.values()))
        self.assertEqual(
            set(ed.EVENT_DATA['missing_jump_events']),
            {20064, 20074, 20083, 20113, 30012, 30016, 30025, 40042},
        )
        self.assertEqual(ed.EFFECTS[6002111]['action'], 6)
        self.assertEqual(ed.EFFECTS[6002111]['params'], [1330001])
        with open(_EVENT_DATA_PATH, 'rb') as stream:
            self.assertEqual(hashlib.sha256(stream.read()).hexdigest(), _EVENT_DATA_SHA256)

        for opt_id, (missing_effect_id, relic_id) in _EXPECTED_BINDINGS.items():
            raw_opt = ed.EVENT_OPTIONS[opt_id]
            self.assertIn(missing_effect_id, raw_opt['effect_ids'])
            self.assertNotIn(missing_effect_id, ed.EFFECTS)
            self.assertEqual(ed.OPTION_ITEM_PREVIEWS[opt_id], [{'id': relic_id, 'rare': 1}])
            view, _jump_id = ev.validate_option_semantics(opt_id)
            self.assertEqual(view['effect_ids'], ())
            self.assertEqual(view['effective_steps'], (('relic', relic_id),))
            self.assertEqual(view['local_relic_bindings'], (relic_id,))

    def test_effect_order_is_preserved_and_unlisted_missing_effects_still_fail(self):
        known_ids = [
            eid for eid, effect in sorted(ed.EFFECTS.items())
            if effect['action'] in (1, 2, 8, 9, 10, 12, 14, 15, 16, 17, 21, 22)
        ][:2]
        self.assertEqual(len(known_ids), 2)
        patched_opt = dict(ed.EVENT_OPTIONS[100901])
        patched_opt['effect_ids'] = [known_ids[0], 307101, known_ids[1]]
        with patch.dict(ed.EVENT_OPTIONS, {100901: patched_opt}):
            view, _jump_id = ev.validate_option_semantics(100901)
        self.assertEqual(
            view['effective_steps'],
            (('effect', known_ids[0]), ('relic', 1310023), ('effect', known_ids[1])),
        )

        forged_opt_id = 987654321
        with patch.dict(ed.EVENT_OPTIONS, {
            forged_opt_id: {'effect_ids': [987654322], 'jump_event_id': 0},
        }):
            with self.assertRaisesRegex(ValueError, 'rogue-event-effect-missing:987654322'):
                ev.validate_option_semantics(forged_opt_id)

        # A preview by itself never grants access to an option whose known effect is unsupported action 6.
        with self.assertRaisesRegex(ValueError, 'rogue-event-action-unsupported:6'):
            ev.validate_option_semantics(600421)

    def test_all_eight_missing_jump_options_are_hidden_and_direct_or_forged_clicks_fail(self):
        expected = {
            200613: 20064,
            200713: 20074,
            200803: 20083,
            201103: 20113,
            300111: 30012,
            300151: 30016,
            300222: 30025,
            400402: 40042,
        }
        self.assertEqual(rules.UNSUPPORTED_MISSING_JUMP_OPTION_IDS, frozenset(expected))
        state = _start_run(_floor_choices(1))
        for opt_id, jump_id in expected.items():
            parents = [event_id for event_id, event in ed.EVENTS.items() if opt_id in event['option_list']]
            self.assertEqual(len(parents), 1)
            parent_id = parents[0]
            self.assertEqual(ev.effective_jump_event_id(opt_id), jump_id)
            self.assertNotIn(jump_id, ed.EVENTS)
            visible_state = deepcopy(state)
            with patch.object(ev, 'evaluate_option', return_value=True):
                if parent_id == 30015:
                    with self.assertRaisesRegex(ValueError, 'rogue-event-unsupported'):
                        ev.resolve_event_options(visible_state, parent_id)
                else:
                    visible = ev.resolve_event_options(visible_state, parent_id)
                    self.assertNotIn(opt_id, visible)
            with self.assertRaisesRegex(ValueError, f'rogue-event-jump-missing:{jump_id}'):
                ev.validate_option_semantics(opt_id)

        # A persisted pending head from an older build can still name a filtered option;
        # its click must fail before mutation and leave the original state untouched.
        win1, _ = _win_battle(state, 102, bid=6001)
        treasures1 = _unowned_treasures_by_tier(win1, 1, 3)
        reward1 = rt.prepare_battle_treasure_reward(win1, treasures1, 10, frozenset())
        after1, _, _ = rt.claim_battle_treasure(
            reward1, reward1['pending']['revision'], treasures1[0], frozenset(),
        )
        win2, _ = _win_battle(after1, 201, bid=6002)
        treasures2 = _unowned_treasures_by_tier(win2, 2, 3)
        reward2 = rt.prepare_battle_treasure_reward(win2, treasures2, 10, frozenset())
        ready, _, _ = rt.claim_battle_treasure(
            reward2, reward2['pending']['revision'], treasures2[0], frozenset(),
        )
        forged = rt.open_choice_event(ready, 302)[0]
        forged_opt_id = 200613
        parent_id = next(event_id for event_id, event in ed.EVENTS.items()
                         if forged_opt_id in event['option_list'])
        forged['pending']['payload'] = {'event_id': parent_id, 'options': [forged_opt_id]}
        snapshot = deepcopy(forged)
        patched_opt = dict(ed.EVENT_OPTIONS[forged_opt_id])
        patched_opt['condition_list'] = []
        with patch.dict(ed.EVENT_OPTIONS, {forged_opt_id: patched_opt}):
            with self.assertRaisesRegex(ValueError, 'rogue-event-jump-missing:20064'):
                rt.choose_choice_event(
                    forged, forged['pending']['revision'], forged_opt_id,
                )
        self.assertEqual(forged, snapshot)

    def test_all_bindings_replay_once_with_nested_intents_and_real_codec_frames(self):
        for index, (opt_id, (_missing_effect_id, relic_id)) in enumerate(_EXPECTED_BINDINGS.items()):
            with self.subTest(opt_id=opt_id):
                before = _start_run(_floor_choices(1))
                intent = ev.build_event_intent(before, opt_id, rng=random.Random(4000 + index))
                cold_before = _json_cold_roundtrip(before)
                live = deepcopy(before)
                cold = deepcopy(cold_before)
                with patch('random.Random.randint', _forbid_rng), \
                     patch('random.Random.choice', _forbid_rng), \
                     patch('random.Random.sample', _forbid_rng), \
                     patch('random.Random.random', _forbid_rng):
                    live_delta = ev.execute_option_effects(
                        live, opt_id, event_intent=intent, collection=frozenset(), source_type=2,
                    )
                    cold_delta = ev.execute_option_effects(
                        cold, opt_id, event_intent=intent, collection=frozenset(), source_type=2,
                    )
                self.assertEqual(live, cold)
                self.assertEqual(live_delta, cold_delta)

                expected_grants = [relic_id]
                if relic_id == 1330001:
                    expected_grants.append(1330002)
                self.assertTrue(set(expected_grants) <= set(live['other_items']))
                self.assertTrue(set(expected_grants) <= set(live_delta['adds']))
                new_ops = [row for row in live_delta['operate_rows'] if row.get('is_new') == 1]
                self.assertEqual(set(live_delta['adds']), {row['id'] for row in new_ops})
                grant_ops = [row for row in new_ops if row['id'] in expected_grants]
                self.assertEqual({row['id'] for row in grant_ops}, set(expected_grants))
                self.assertTrue(all(row['source_type'] == 2 for row in grant_ops))

                frames = rt.event_notifications(
                    live, opening=False, before=before, delta=live_delta,
                )
                rt.preflight_frames(self.codec, frames, 1)

                if relic_id in p301.POOL301_ID_SET:
                    expected_effects = {row['id'] for row in p301.ITEM_EFFECTS[relic_id]}
                elif relic_id == 1330001:
                    expected_effects = {13300011}
                else:
                    expected_effects = set()
                live_effects = {row['effect_id'] for row in live['effects']}
                self.assertTrue(expected_effects <= live_effects)

                held_snapshot = deepcopy(live)
                repeat_intent = ev.build_event_intent(live, opt_id, rng=_NoRng())
                self.assertIsNone(repeat_intent)
                repeated_delta = ev.execute_option_effects(
                    live, opt_id, event_intent=repeat_intent,
                    collection=frozenset(), source_type=2,
                )
                self.assertEqual(repeated_delta['adds'], [])
                self.assertEqual(repeated_delta['item_rows'], [])
                self.assertEqual(repeated_delta['operate_rows'], [])
                self.assertFalse(repeated_delta['mutated_heroes'])
                self.assertEqual(live, held_snapshot)

    def test_pool303_direct_grants_keep_native_metadata_and_apply_only_1330001_chain(self):
        state = _start_run(_floor_choices(1))
        before_attrs = deepcopy(state['attrs'])
        adds, item_rows, operate_rows, mutated_heroes = ev.apply_any_relic_acquisition(
            state, 1330001, frozenset(), source_type=2,
        )
        self.assertEqual(adds, [1330001, 1330002])
        self.assertEqual([row['other_list'] for row in item_rows], [[1330001], [1330002]])
        self.assertEqual([row['id'] for row in operate_rows], [1330001, 1330002])
        self.assertEqual([row['is_new'] for row in operate_rows], [1, 1])
        self.assertFalse(mutated_heroes)
        self.assertEqual(state['attrs'], before_attrs)
        self.assertEqual(ed.POOL303_EFFECTS[13300012]['moment'], 3)
        self.assertEqual(ed.POOL303_EFFECTS[13300012]['action'], 1006)
        self.assertEqual(ed.POOL303_EFFECTS[13300012]['params'], [1330002])
        projected = next(row for row in state['effects'] if row['effect_id'] == 13300011)
        self.assertEqual(projected['source_id'], 1330001)
        self.assertEqual(projected['left_time'], p301.PERMANENT_LEFT_TIME)

        snapshot = deepcopy(state)
        repeated = ev.apply_any_relic_acquisition(state, 1330001, frozenset(), source_type=2)
        self.assertEqual(repeated, ([], [], [], False))
        self.assertEqual(state, snapshot)

        only_1330003 = _start_run(_floor_choices(1))
        adds_3, rows_3, ops_3, changed_heroes_3 = ev.apply_any_relic_acquisition(
            only_1330003, 1330003, frozenset(), source_type=2,
        )
        self.assertEqual(adds_3, [1330003])
        self.assertEqual([row['other_list'] for row in rows_3], [[1330003]])
        self.assertEqual([row['id'] for row in ops_3], [1330003])
        self.assertFalse(changed_heroes_3)
        self.assertNotIn(1330002, only_1330003['other_items'])
        self.assertEqual(only_1330003['attrs'], before_attrs)


if __name__ == '__main__':
    unittest.main()
